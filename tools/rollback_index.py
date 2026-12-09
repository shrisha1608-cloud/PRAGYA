"""
Rollback PRAGYA's active FAISS index generation pointer safely.

Usage:
    python tools/rollback_index.py --generation 3
    python tools/rollback_index.py --index-dir data/index --generation 3

Guarantees:
    * Never deletes any generation directory (e.g. gen_4 stays on disk).
    * Verifies target generation's FAISS index and metadata exist and have
      matching vector counts before switching.
    * Atomically updates top-level compat files and index_manifest.json.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path

import faiss

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _atomic_write_json(target: Path, payload: dict) -> None:
    tmp = target.with_name(f".{target.name}.{os.getpid()}.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, target)


def rollback_to_generation(*, index_dir: Path, target_generation: int) -> dict:
    """Switch active generation in index_manifest.json to target_generation."""
    index_dir = Path(index_dir)
    gen_dir = index_dir / "generations" / f"gen_{target_generation}"
    gen_idx = gen_dir / "pragya_pdf.faiss"
    gen_meta = gen_dir / "metadata_pdf.json"
    manifest_path = index_dir / "index_manifest.json"

    if not gen_idx.exists() or not gen_meta.exists():
        raise FileNotFoundError(
            f"Target generation gen_{target_generation} is incomplete under {gen_dir}"
        )

    idx = faiss.read_index(str(gen_idx))
    meta = json.loads(gen_meta.read_text(encoding="utf-8"))
    if not isinstance(meta, list) or idx.ntotal != len(meta):
        raise RuntimeError(
            f"Target generation gen_{target_generation} mismatch: "
            f"faiss={idx.ntotal}, metadata={len(meta) if isinstance(meta, list) else 'invalid'}"
        )

    # Load existing manifest or construct one from target metadata
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    else:
        manifest = {"version": 2, "embedding_model": "qwen3-embedding:0.6b", "documents": {}}

    # Rebuild document ranges accurately from target metadata
    docs: dict = {}
    old_docs = manifest.get("documents", {}) if isinstance(manifest, dict) else {}
    for pos, item in enumerate(meta):
        src = item.get("source") or "unknown"
        entry = docs.setdefault(
            src,
            {
                "fingerprint": (old_docs.get(src) or {}).get("fingerprint"),
                "chunks": 0,
                "start_vector_id": pos,
                "end_vector_id": pos,
                "indexed_at": (old_docs.get(src) or {}).get("indexed_at"),
            },
        )
        entry["chunks"] += 1
        entry["end_vector_id"] = pos

    manifest["version"] = 2
    manifest["generation"] = int(target_generation)
    manifest["dimension"] = int(idx.d)
    manifest["next_vector_id"] = int(idx.ntotal)
    manifest["documents"] = docs

    # Update top-level compat copies atomically as well
    top_idx = index_dir / "pragya_pdf.faiss"
    top_meta = index_dir / "metadata_pdf.json"
    tmp_idx = index_dir / f".pragya_pdf.faiss.{os.getpid()}.tmp"
    faiss.write_index(idx, str(tmp_idx))
    os.replace(tmp_idx, top_idx)
    _atomic_write_json(top_meta, meta)
    _atomic_write_json(manifest_path, manifest)

    return {
        "status": "ROLLED_BACK",
        "generation": int(target_generation),
        "vectors": int(idx.ntotal),
        "dimension": int(idx.d),
        "documents": len(docs),
        "faiss_sha256": _sha256(gen_idx),
        "metadata_sha256": _sha256(gen_meta),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Rollback PRAGYA FAISS index to an existing generation.")
    parser.add_argument("--index-dir", type=Path, default=PROJECT_ROOT / "data" / "index")
    parser.add_argument("--generation", type=int, required=True, help="Target generation number (e.g., 3)")
    args = parser.parse_args()

    result = rollback_to_generation(index_dir=args.index_dir, target_generation=args.generation)
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
