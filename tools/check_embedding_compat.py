"""
Verify that a remote or upgraded embedding endpoint produces vectors compatible
with PRAGYA's stored FAISS index before pointing production traffic to it.

Checks:
  1. Re-embeds 50 sampled chunks from the active FAISS index generation.
  2. Verifies embedding dimension matches index.d (1024) and minimum cosine
     similarity across all sampled chunks is >= 0.99.
  3. Optionally runs eval/run_retrieval_eval.py in a read-only temp mode.

Usage:
    python tools/check_embedding_compat.py
    python tools/check_embedding_compat.py --sample-size 50 --min-cosine 0.99 --run-retrieval-eval
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Callable, Optional

import faiss
import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def _resolve_gen_files(index_dir: Path) -> tuple[Path, Path, int]:
    manifest_path = index_dir / "index_manifest.json"
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        gen = int(manifest.get("generation") or 0)
        if gen > 0:
            gen_dir = index_dir / "generations" / f"gen_{gen}"
            return gen_dir / "pragya_pdf.faiss", gen_dir / "metadata_pdf.json", gen
    return index_dir / "pragya_pdf.faiss", index_dir / "metadata_pdf.json", 0


def run_compat_check(
    *,
    index_dir: Path,
    sample_size: int = 50,
    min_cosine_threshold: float = 0.99,
    embed_fn: Optional[Callable[[list[str]], np.ndarray]] = None,
) -> dict:
    idx_path, meta_path, gen = _resolve_gen_files(Path(index_dir))
    index = faiss.read_index(str(idx_path))
    metadata = json.loads(meta_path.read_text(encoding="utf-8"))
    if index.ntotal != len(metadata):
        raise RuntimeError(f"Index/metadata mismatch: {index.ntotal} vs {len(metadata)}")

    n = min(sample_size, index.ntotal)
    # Deterministic evenly spaced sample across all documents in the index
    indices = np.linspace(0, index.ntotal - 1, num=n, dtype=int).tolist()
    texts = [metadata[i]["text"] for i in indices]
    stored = np.vstack([index.reconstruct(i) for i in indices]).astype("float32")
    faiss.normalize_L2(stored)

    if embed_fn is None:
        from rag.embedding_model import embed_texts
        fresh = embed_texts(texts, batch_size=8, verbose=False, label="compat")
    else:
        fresh = embed_fn(texts)

    fresh = np.asarray(fresh, dtype="float32")
    if fresh.shape != stored.shape:
        raise RuntimeError(f"Dimension/shape mismatch: fresh={fresh.shape}, stored={stored.shape}")
    faiss.normalize_L2(fresh)

    cosines = np.sum(stored * fresh, axis=1)
    min_cos = float(np.min(cosines))
    mean_cos = float(np.mean(cosines))
    passed = min_cos >= float(min_cosine_threshold)

    return {
        "passed": passed,
        "generation": gen,
        "sampled_chunks": n,
        "dimension": int(index.d),
        "min_cosine": round(min_cos, 6),
        "mean_cosine": round(mean_cos, 6),
        "threshold": float(min_cosine_threshold),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Check embedding compatibility against stored FAISS vectors.")
    parser.add_argument("--index-dir", type=Path, default=PROJECT_ROOT / "data" / "index")
    parser.add_argument("--sample-size", type=int, default=50)
    parser.add_argument("--min-cosine", type=float, default=0.99)
    parser.add_argument("--run-retrieval-eval", action="store_true")
    args = parser.parse_args()

    result = run_compat_check(
        index_dir=args.index_dir,
        sample_size=args.sample_size,
        min_cosine_threshold=args.min_cosine,
    )
    if args.run_retrieval_eval:
        from eval.run_retrieval_eval import run_evaluation
        eval_res = run_evaluation(save_report=False)
        result["retrieval_eval_metrics"] = eval_res.get("metrics")

    print(json.dumps(result, indent=2))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
