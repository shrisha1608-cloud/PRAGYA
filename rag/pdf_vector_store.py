"""
PRAGYA incremental PDF vector store with atomic generation-based persistence.

Guarantees:
    * The FAISS index is NEVER rebuilt from 0 when a new file arrives.
      New vectors continue from the existing index size / last vector id.
    * Only newly uploaded documents are loaded, chunked, and embedded.
    * The embedding model is loaded once per process (rag.embedding_model).
    * Chunks are embedded in batches, not one request per chunk.
    * Persistence uses generation directories + atomic manifest pointer swap
      (with verified temp files + os.replace) so readers never observe a
      partially written index and interrupted writes recover cleanly.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
import threading
from datetime import datetime, timezone
from pathlib import Path

import faiss
import numpy as np

from backend.config import (
    ALLOW_REINDEX as _CFG_ALLOW_REINDEX,
    INDEX_DIR as _CFG_INDEX_DIR,
    UPLOAD_DIR as _CFG_UPLOAD_DIR,
)
from rag.embedding_model import (
    BATCH_SIZE,
    EMBEDDING_MODEL,
    EXPECTED_DIMENSION,
    embed_texts,
    load_model,
)
from rag.pdf_chunker import create_chunks
from rag.pdf_loader import load_pdf

logger = logging.getLogger("pragya.vector_store")

# ============================================================
# CONFIGURATION
# ============================================================

PROJECT_ROOT = Path(__file__).resolve().parents[1]

PDF_DIR = _CFG_UPLOAD_DIR
INDEX_DIR = _CFG_INDEX_DIR

INDEX_PATH = INDEX_DIR / "pragya_pdf.faiss"
METADATA_PATH = INDEX_DIR / "metadata_pdf.json"
MANIFEST_PATH = INDEX_DIR / "index_manifest.json"

MAX_CHARS = 1200
ALLOW_REINDEX = _CFG_ALLOW_REINDEX

# Shared reentrant lock synchronizing index reads/loads and atomic commits.
_INDEX_LOCK = threading.RLock()


def get_index_lock() -> threading.RLock:
    """Return the shared lock coordinating index reads and writes."""
    return _INDEX_LOCK


# ============================================================
# BACKWARD COMPATIBLE EMBEDDING HELPER
# ============================================================

def create_embeddings(texts):
    """Kept for compatibility: batched, shared-model embedding."""
    if not texts:
        return []
    return embed_texts(texts).tolist()


# ============================================================
# FINGERPRINTING
# ============================================================

def file_fingerprint(path) -> str:
    """Content SHA-256 hash used to detect genuinely new / changed files."""
    digest = hashlib.sha256()
    with open(path, "rb") as file:
        for block in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


# ============================================================
# ATOMIC FILE HELPERS
# ============================================================

def _atomic_write_json(target: Path, payload) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = target.with_name(f".{target.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        with open(tmp_path, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=2, ensure_ascii=False)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, target)
    except Exception:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def _atomic_write_faiss(target: Path, index) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = target.with_name(f".{target.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        faiss.write_index(index, str(tmp_path))
        # Verify the written FAISS file can be read back cleanly before replacing.
        verified = faiss.read_index(str(tmp_path))
        if verified.ntotal != index.ntotal:
            raise RuntimeError(
                f"FAISS temp verification failed: wrote {index.ntotal}, read {verified.ntotal}"
            )
        os.replace(tmp_path, target)
    except Exception:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def _generations_dir() -> Path:
    return INDEX_DIR / "generations"


def _cleanup_stale_generations(keep_generations: set[int]) -> None:
    """Remove old uncommitted/superseded generation folders while keeping recent valid ones."""
    gen_root = _generations_dir()
    if not gen_root.exists():
        return
    for entry in gen_root.iterdir():
        if not entry.is_dir():
            continue
        if entry.name.startswith("gen_"):
            try:
                gen_num = int(entry.name.split("_", 1)[1])
            except ValueError:
                gen_num = -1
            if gen_num not in keep_generations:
                shutil.rmtree(entry, ignore_errors=True)
        elif entry.name.startswith(".tmp_"):
            shutil.rmtree(entry, ignore_errors=True)


# ============================================================
# MANIFEST
# ============================================================

def _empty_manifest():
    return {
        "version": 2,
        "generation": 0,
        "embedding_model": EMBEDDING_MODEL,
        "dimension": EXPECTED_DIMENSION,
        "next_vector_id": 0,
        "documents": {},
    }


def _manifest_from_metadata(metadata):
    """Rebuild a manifest for a legacy index created before manifests existed."""
    manifest = _empty_manifest()
    for position, item in enumerate(metadata):
        source = item.get("source") or "unknown"
        document = manifest["documents"].setdefault(
            source,
            {
                "fingerprint": None,
                "chunks": 0,
                "start_vector_id": position,
                "end_vector_id": position,
                "indexed_at": None,
            },
        )
        document["chunks"] += 1
        document["end_vector_id"] = position
    manifest["next_vector_id"] = len(metadata)
    return manifest


def load_manifest(metadata=None):
    if MANIFEST_PATH.exists():
        try:
            with open(MANIFEST_PATH, "r", encoding="utf-8") as file:
                manifest = json.load(file)
        except (OSError, json.JSONDecodeError):
            manifest = None

        if isinstance(manifest, dict) and "documents" in manifest:
            manifest.setdefault("version", 2)
            manifest.setdefault("generation", 0)
            if metadata is not None:
                manifest.setdefault("next_vector_id", len(metadata))
            return manifest

    return _manifest_from_metadata(metadata or [])


def save_manifest(manifest):
    _atomic_write_json(MANIFEST_PATH, manifest)


# ============================================================
# INDEX LOADING
# ============================================================

def create_empty_index():
    """Create a new empty FAISS index (cosine similarity via inner product on L2-normalized vectors)."""
    return faiss.IndexFlatIP(EXPECTED_DIMENSION)


def _resolve_active_files() -> tuple[Path, Path]:
    """
    Resolve the active (index_path, metadata_path).

    If index_manifest.json points to a committed generation directory whose files
    both exist, prefer that generation (atomic snapshot). Otherwise fall back to
    the legacy top-level INDEX_PATH / METADATA_PATH.
    """
    if MANIFEST_PATH.exists():
        try:
            manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
            gen = manifest.get("generation")
            if isinstance(gen, int) and gen > 0:
                gen_dir = _generations_dir() / f"gen_{gen}"
                gen_idx = gen_dir / "pragya_pdf.faiss"
                gen_meta = gen_dir / "metadata_pdf.json"
                if gen_idx.exists() and gen_meta.exists():
                    return gen_idx, gen_meta
        except (OSError, json.JSONDecodeError):
            pass
    return INDEX_PATH, METADATA_PATH


def load_existing_index():
    """
    Load the existing FAISS index and metadata atomically under _INDEX_LOCK.

    Returns (index, metadata); (None, []) when nothing is indexed yet.
    """
    with _INDEX_LOCK:
        active_index_path, active_metadata_path = _resolve_active_files()
        index_exists = active_index_path.exists()
        metadata_exists = active_metadata_path.exists()

        if not index_exists and not metadata_exists:
            return None, []

        if index_exists != metadata_exists:
            raise RuntimeError(
                "FAISS index and metadata files are inconsistent. "
                "Both files must exist together."
            )

        index = faiss.read_index(str(active_index_path))
        with open(active_metadata_path, "r", encoding="utf-8") as file:
            metadata = json.load(file)

        if not isinstance(metadata, list):
            raise RuntimeError("Metadata file must contain a JSON list.")

        if index.ntotal != len(metadata):
            raise RuntimeError(
                "Existing FAISS index and metadata counts do not match. "
                f"FAISS vectors: {index.ntotal}, metadata entries: {len(metadata)}"
            )

        return index, metadata


def index_size() -> int:
    """Current number of vectors on disk (0 when no index exists)."""
    index, _ = load_existing_index()
    if index is None:
        return 0
    return int(index.ntotal)


def get_index_health() -> dict:
    """
    Inspect the actual FAISS index state without fabricating availability.

    Returns one of:
        INDEX_DIR_MISSING | INDEX_NOT_INITIALIZED | EMPTY_INDEX | READY | INDEX_LOAD_ERROR
    """
    with _INDEX_LOCK:
        if not INDEX_DIR.exists():
            return {
                "status": "INDEX_DIR_MISSING",
                "ready": False,
                "indexed_vectors": 0,
                "indexed_documents": 0,
                "dimension": EXPECTED_DIMENSION,
                "generation": 0,
                "detail": "Index directory does not exist yet. Run `python -m rag.pdf_vector_store` or upload a PDF.",
            }

        idx_path, meta_path = _resolve_active_files()
        idx_exists = idx_path.exists()
        meta_exists = meta_path.exists()

        if not idx_exists and not meta_exists:
            return {
                "status": "INDEX_NOT_INITIALIZED",
                "ready": False,
                "indexed_vectors": 0,
                "indexed_documents": 0,
                "dimension": EXPECTED_DIMENSION,
                "generation": 0,
                "detail": "Index directory exists, but no FAISS index has been built yet.",
            }

        if idx_exists != meta_exists:
            return {
                "status": "INDEX_LOAD_ERROR",
                "ready": False,
                "indexed_vectors": None,
                "indexed_documents": None,
                "dimension": None,
                "generation": None,
                "detail": "FAISS index and metadata files are inconsistent (one is missing).",
            }

        try:
            index, metadata = load_existing_index()
            manifest = load_manifest(metadata)
            vec_count = int(index.ntotal) if index is not None else 0
            doc_count = len({item.get("source") for item in metadata if item.get("source")})
            dim = int(index.d) if index is not None else None

            if dim is not None and dim != EXPECTED_DIMENSION:
                return {
                    "status": "INDEX_LOAD_ERROR",
                    "ready": False,
                    "indexed_vectors": vec_count,
                    "indexed_documents": doc_count,
                    "dimension": dim,
                    "generation": manifest.get("generation", 0),
                    "detail": f"Embedding dimension mismatch: index has {dim}, expected {EXPECTED_DIMENSION}.",
                }

            if vec_count == 0:
                return {
                    "status": "EMPTY_INDEX",
                    "ready": False,
                    "indexed_vectors": 0,
                    "indexed_documents": 0,
                    "dimension": dim,
                    "generation": manifest.get("generation", 0),
                    "detail": "FAISS index is loaded but contains 0 vectors.",
                }

            return {
                "status": "READY",
                "ready": True,
                "indexed_vectors": vec_count,
                "indexed_documents": doc_count,
                "dimension": dim,
                "generation": manifest.get("generation", 0),
                "detail": f"Operational ({vec_count} vectors across {doc_count} document(s)).",
            }
        except Exception as exc:
            return {
                "status": "INDEX_LOAD_ERROR",
                "ready": False,
                "indexed_vectors": None,
                "indexed_documents": None,
                "dimension": None,
                "generation": None,
                "detail": f"Failed to load FAISS index: {exc}",
            }


# ============================================================
# PROCESS A SINGLE PDF
# ============================================================

def process_pdf(pdf_path: Path):
    """Load ONE new PDF and produce validated chunks."""
    pages = load_pdf(pdf_path)
    chunks = create_chunks(pages, max_chars=MAX_CHARS)

    valid_chunks = []
    for chunk in chunks:
        text = chunk.get("text", "").strip()
        if not text:
            continue
        valid_chunks.append({
            "source": chunk.get("source") or pdf_path.name,
            "page": chunk.get("page"),
            "pages": chunk.get("pages", []),
            "printed_page": chunk.get("printed_page"),
            "start_char": chunk.get("start_char", 0),
            "end_char": chunk.get("end_char", len(text)),
            "text_sha256": chunk.get("text_sha256") or hashlib.sha256(text.encode("utf-8")).hexdigest(),
            "chunk_id": chunk.get("chunk_id"),
            "section": chunk.get("section", ""),
            "text": text,
        })

    return valid_chunks


# ============================================================
# EMBEDDING IN BATCHES
# ============================================================

def embed_chunks_in_batches(chunks, batch_size=None, verbose=True):
    """Embed new chunks in batches using the shared model and L2-normalize."""
    texts = [chunk["text"] for chunk in chunks]
    load_model(verbose=verbose)
    vectors = embed_texts(
        texts,
        batch_size=batch_size or BATCH_SIZE,
        verbose=verbose,
        label="chunks",
    )
    faiss.normalize_L2(vectors)
    return vectors


# ============================================================
# RESOLVE TARGET PDFS
# ============================================================

def _resolve_targets(only=None) -> list[Path]:
    if only is None:
        return sorted(PDF_DIR.glob("*.pdf"))

    if isinstance(only, (str, Path)):
        only = [only]

    resolved = []
    for target in only:
        path = Path(target)
        if not path.is_absolute():
            path = PDF_DIR / path.name
        if not path.exists():
            raise FileNotFoundError(f"PDF not found: {path}")
        resolved.append(path)
    return resolved


# ============================================================
# ATOMIC COMMIT OF A NEW INDEX GENERATION
# ============================================================

def _commit_generation(index, metadata, manifest) -> int:
    """
    Persist (index, metadata, manifest) atomically using a generation directory.

    Steps:
        1. Write index & metadata into a temporary staging directory.
        2. Re-read and verify vector count == metadata count.
        3. Rename staging directory to generations/gen_<next_gen>.
        4. Atomically update top-level INDEX_PATH and METADATA_PATH (for compat).
        5. Atomically swap index_manifest.json to point to gen_<next_gen>.
        6. Clean up older generations while keeping previous generation as backup.
    """
    INDEX_DIR.mkdir(parents=True, exist_ok=True)
    gen_root = _generations_dir()
    gen_root.mkdir(parents=True, exist_ok=True)

    prev_gen = int(manifest.get("generation", 0) or 0)
    next_gen = prev_gen + 1

    staging_dir = gen_root / f".tmp_gen_{next_gen}_{os.getpid()}_{threading.get_ident()}"
    final_gen_dir = gen_root / f"gen_{next_gen}"

    if staging_dir.exists():
        shutil.rmtree(staging_dir, ignore_errors=True)
    staging_dir.mkdir(parents=True, exist_ok=True)

    try:
        staged_index = staging_dir / "pragya_pdf.faiss"
        staged_metadata = staging_dir / "metadata_pdf.json"

        faiss.write_index(index, str(staged_index))
        _atomic_write_json(staged_metadata, metadata)

        # Validate staged files before publishing
        verify_idx = faiss.read_index(str(staged_index))
        verify_meta = json.loads(staged_metadata.read_text(encoding="utf-8"))
        if verify_idx.ntotal != len(verify_meta) or verify_idx.ntotal != index.ntotal:
            raise RuntimeError(
                f"Staged generation verification failed: index={verify_idx.ntotal}, meta={len(verify_meta)}"
            )

        if final_gen_dir.exists():
            shutil.rmtree(final_gen_dir, ignore_errors=True)
        os.replace(staging_dir, final_gen_dir)

        # Also update top-level files atomically for backward compatibility
        _atomic_write_faiss(INDEX_PATH, index)
        _atomic_write_json(METADATA_PATH, metadata)

        manifest["version"] = 2
        manifest["generation"] = next_gen
        _atomic_write_json(MANIFEST_PATH, manifest)

        # Keep current and previous valid generation
        keep = {next_gen}
        if prev_gen > 0:
            keep.add(prev_gen)
        _cleanup_stale_generations(keep)

        return next_gen
    except Exception:
        shutil.rmtree(staging_dir, ignore_errors=True)
        raise


# ============================================================
# INCREMENTAL INDEX BUILDER
# ============================================================

def build_pdf_index(only=None, batch_size=None):
    """
    Incrementally index new PDFs without rebuilding the FAISS index.

    Args:
        only: Optional filename, Path, or iterable of filenames/Paths to index.
              When omitted, scans PDF_DIR and indexes only files not yet in the
              manifest.
        batch_size: Optional embedding batch size override.
    """
    with _INDEX_LOCK:
        return _build_pdf_index(only=only, batch_size=batch_size)


def _build_pdf_index(only=None, batch_size=None):
    if not PDF_DIR.exists():
        logger.warning("PDF directory not found: %s", PDF_DIR)
        return {"status": "NO_PDF_DIR", "added_vectors": 0}

    pdf_files = _resolve_targets(only)
    if not pdf_files:
        return {"status": "NO_FILES", "added_vectors": 0}

    index, metadata = load_existing_index()
    if index is None:
        index = create_empty_index()

    manifest = load_manifest(metadata)
    start_vector_id = index.ntotal

    new_chunks = []
    new_documents = []
    skipped = []

    for pdf_path in pdf_files:
        record = manifest["documents"].get(pdf_path.name)
        if record is not None:
            fingerprint = file_fingerprint(pdf_path)
            if record.get("fingerprint") in (None, fingerprint):
                skipped.append(pdf_path.name)
                continue
            if not ALLOW_REINDEX:
                skipped.append(pdf_path.name)
                continue

        document_chunks = process_pdf(pdf_path)
        if not document_chunks:
            skipped.append(pdf_path.name)
            continue

        new_documents.append((pdf_path, document_chunks))
        new_chunks.extend(document_chunks)

    if not new_chunks:
        return {
            "status": "NO_NEW_DOCUMENTS",
            "added_vectors": 0,
            "start_vector_id": start_vector_id,
            "total_vectors": index.ntotal,
            "skipped": skipped,
        }

    vectors = embed_chunks_in_batches(new_chunks, batch_size=batch_size)

    if index.d != vectors.shape[1]:
        raise RuntimeError(
            f"FAISS index dimension {index.d} does not match "
            f"embedding dimension {vectors.shape[1]}."
        )

    index.add(vectors)
    if index.ntotal != start_vector_id + len(new_chunks):
        raise RuntimeError(
            "FAISS append did not continue from the existing index size. "
            f"Expected {start_vector_id + len(new_chunks)}, got {index.ntotal}."
        )

    timestamp = datetime.now(timezone.utc).isoformat()
    vector_id = start_vector_id

    for pdf_path, document_chunks in new_documents:
        document_start = vector_id
        for chunk in document_chunks:
            metadata.append({
                "vector_id": vector_id,
                "source": chunk["source"],
                "page": chunk.get("page"),
                "pages": chunk.get("pages", []),
                "printed_page": chunk.get("printed_page"),
                "start_char": chunk.get("start_char", 0),
                "end_char": chunk.get("end_char", len(chunk["text"])),
                "text_sha256": chunk.get("text_sha256") or hashlib.sha256(chunk["text"].encode("utf-8")).hexdigest(),
                "chunk_id": chunk["chunk_id"],
                "section": chunk.get("section", ""),
                "text": chunk["text"],
            })
            vector_id += 1

        manifest["documents"][pdf_path.name] = {
            "fingerprint": file_fingerprint(pdf_path),
            "chunks": len(document_chunks),
            "start_vector_id": document_start,
            "end_vector_id": vector_id - 1,
            "indexed_at": timestamp,
        }

    manifest["next_vector_id"] = vector_id
    manifest["embedding_model"] = EMBEDDING_MODEL
    manifest["dimension"] = int(index.d)

    if len(metadata) != index.ntotal:
        raise RuntimeError(
            "Final metadata count does not match FAISS vector count. "
            f"Metadata: {len(metadata)}, vectors: {index.ntotal}"
        )

    generation = _commit_generation(index, metadata, manifest)
    logger.info(
        "Indexed %d document(s), added %d vectors (total=%d, generation=%d)",
        len(new_documents),
        len(new_chunks),
        index.ntotal,
        generation,
    )

    return {
        "status": "INDEXED",
        "documents": [pdf.name for pdf, _ in new_documents],
        "added_vectors": len(new_chunks),
        "start_vector_id": start_vector_id,
        "end_vector_id": index.ntotal - 1,
        "total_vectors": index.ntotal,
        "generation": generation,
        "skipped": skipped,
    }


def index_document(pdf_filename, batch_size=None):
    """Index a single newly uploaded PDF incrementally."""
    return build_pdf_index(only=[pdf_filename], batch_size=batch_size)


if __name__ == "__main__":
    result = build_pdf_index()
    print(json.dumps(result, indent=2))
