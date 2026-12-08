"""
Incremental text vector store (data/demo corpus).

Same guarantees as the PDF store: the index is never rebuilt from 0,
only new source files are chunked and embedded, embeddings are batched,
and new vectors are appended to the existing index continuing from the
current index size.
"""

import json
from datetime import datetime, timezone
from pathlib import Path

import faiss
import numpy as np

from rag.loader import load_documents
from rag.chunker import chunk_text
from rag.embedding_model import EXPECTED_DIMENSION, embed_texts, load_model


PROJECT_ROOT = Path(__file__).resolve().parents[1]

INDEX_DIR = PROJECT_ROOT / "data" / "index"
INDEX_FILE = INDEX_DIR / "pragya.faiss"
METADATA_FILE = INDEX_DIR / "metadata.json"

CHUNK_SIZE = 500
CHUNK_OVERLAP = 100


def _load_store():
    """Return (index, chunks) or (None, []) when nothing is indexed."""

    if not INDEX_FILE.exists() or not METADATA_FILE.exists():
        return None, []

    index = faiss.read_index(str(INDEX_FILE))

    with open(METADATA_FILE, "r", encoding="utf-8") as file:
        chunks = json.load(file)

    if index.ntotal != len(chunks):
        raise RuntimeError(
            "FAISS / metadata mismatch: "
            f"FAISS={index.ntotal}, metadata={len(chunks)}"
        )

    return index, chunks


def _save_store(index, chunks):

    INDEX_DIR.mkdir(parents=True, exist_ok=True)

    faiss.write_index(index, str(INDEX_FILE))

    with open(METADATA_FILE, "w", encoding="utf-8") as file:
        json.dump(chunks, file, indent=2, ensure_ascii=False)


def build_index(only=None, batch_size=None):
    """
    Incrementally index the demo documents.

    Args:
        only: optional source filename / list of filenames that were
              newly added. Documents already present in the metadata
              are never re-embedded.
    """

    index, chunks = _load_store()

    if index is None:
        index = faiss.IndexFlatL2(EXPECTED_DIMENSION)

    start_vector_id = index.ntotal

    indexed_sources = {
        item.get("source")
        for item in chunks
        if item.get("source")
    }

    if isinstance(only, (str, Path)):
        only = [only]

    wanted = (
        {Path(item).name for item in only}
        if only is not None
        else None
    )

    documents = load_documents()

    new_chunks = []

    for document in documents:

        source = document["source"]

        if wanted is not None and source not in wanted:
            continue

        if source in indexed_sources:
            print(f"SKIPPING already indexed document: {source}")
            continue

        for chunk in chunk_text(
            document["text"],
            chunk_size=CHUNK_SIZE,
            overlap=CHUNK_OVERLAP
        ):
            new_chunks.append({
                "source": source,
                "text": chunk
            })

    if not new_chunks:
        print("No new documents to index.")
        print(f"Existing vectors: {index.ntotal}")
        return index, chunks

    print(f"New chunks to embed: {len(new_chunks)}")
    print(f"New vectors will start at id: {start_vector_id}")

    vectors = embed_texts(
        [chunk["text"] for chunk in new_chunks],
        batch_size=batch_size,
        verbose=True
    )

    if index.d != vectors.shape[1]:
        raise RuntimeError(
            f"FAISS index dimension {index.d} does not match "
            f"embedding dimension {vectors.shape[1]}."
        )

    index.add(vectors)

    timestamp = datetime.now(timezone.utc).isoformat()

    vector_id = start_vector_id

    for chunk in new_chunks:
        chunk["vector_id"] = vector_id
        chunk["indexed_at"] = timestamp
        chunks.append(chunk)
        vector_id += 1

    if len(chunks) != index.ntotal:
        raise RuntimeError(
            "Final metadata count does not match FAISS vector count. "
            f"Metadata: {len(chunks)}, vectors: {index.ntotal}"
        )

    _save_store(index, chunks)

    print("FAISS index updated incrementally.")
    print(f"Added vectors: {len(new_chunks)}")
    print(f"Vector id range: {start_vector_id}-{index.ntotal - 1}")
    print(f"Total chunks indexed: {len(chunks)}")
    print(f"Index saved to: {INDEX_FILE}")
    print(f"Metadata saved to: {METADATA_FILE}")

    return index, chunks


def load_index():

    index, chunks = _load_store()

    if index is None:
        print("No saved index found. Building a new index...")
        return build_index()

    print("Existing FAISS index loaded.")
    print(f"Total chunks available: {len(chunks)}")

    return index, chunks


if __name__ == "__main__":
    load_model(verbose=True)
    build_index()
