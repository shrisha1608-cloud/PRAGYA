"""
Read-only held-out faithfulness evaluation runner for the repository owner.

Usage (run by the owner once eval/heldout/heldout.jsonl is populated):
    python eval/run_heldout.py
    python eval/run_heldout.py --dataset eval/heldout/heldout.jsonl --out report.json

Expected JSONL schema (one JSON object per line):
    {
      "id": "H001",
      "category": "negation",
      "language": "en",
      "claim": "...",
      "passage": "...",
      "expected": "CONTRADICTED"   # SUPPORTED | PARTIALLY_SUPPORTED | CONTRADICTED | UNSUPPORTED
    }

Guarantees:
    * Read-only: never modifies or creates files inside eval/heldout/.
    * Uses lexical+structural validator by default (use_llm_entailment=False, use_embeddings=False)
      matching production serving behavior.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from rag.evidence_validator import validate_claim

CLASSES = ("SUPPORTED", "PARTIALLY_SUPPORTED", "CONTRADICTED", "UNSUPPORTED")
DEFAULT_DATASET = PROJECT_ROOT / "eval" / "heldout" / "heldout.jsonl"


def _load_jsonl(path: Path) -> List[Dict]:
    items: List[Dict] = []
    with open(path, "r", encoding="utf-8") as handle:
        for line_no, raw in enumerate(handle, start=1):
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            obj = json.loads(line)
            expected = (obj.get("expected") or obj.get("label") or "").strip().upper()
            if expected not in CLASSES:
                raise ValueError(f"Line {line_no}: invalid expected label {expected!r}")
            items.append({
                "id": obj.get("id") or f"H{line_no:03d}",
                "category": obj.get("category") or "uncategorized",
                "language": (obj.get("language") or "en").strip().lower(),
                "claim": str(obj.get("claim") or ""),
                "passage": str(obj.get("passage") or ""),
                "expected": expected,
            })
    return items


def evaluate_heldout(dataset_path: Path) -> Dict:
    if not dataset_path.exists():
        raise FileNotFoundError(
            f"Held-out dataset not found at {dataset_path}. "
            "Populate eval/heldout/heldout.jsonl locally and re-run."
        )

    items = _load_jsonl(dataset_path)
    t0 = time.perf_counter()

    per_class = {c: {"tp": 0, "fp": 0, "fn": 0} for c in CLASSES}
    by_category: Dict[str, Dict] = defaultdict(lambda: {"total": 0, "correct": 0, "gold_non_supported": 0, "false_supported": 0})
    by_language: Dict[str, Dict] = defaultdict(lambda: {"total": 0, "correct": 0, "gold_non_supported": 0, "false_supported": 0})

    correct = 0
    gold_non_supported = 0
    false_supported = 0
    errors: List[Dict] = []

    for item in items:
        chunk = {
            "source": "heldout",
            "page": 1,
            "chunk_id": 0,
            "section": "",
            "text": item["passage"],
            "semantic_score": 0.85,
            "hybrid_score": 0.85,
        }
        res = validate_claim(
            item["claim"],
            [chunk],
            use_llm_entailment=False,
            use_embeddings=False,
        )
        got = (res.get("status") or "UNSUPPORTED").strip().upper()
        exp = item["expected"]
        cat = item["category"]
        lang = item["language"]

        by_category[cat]["total"] += 1
        by_language[lang]["total"] += 1

        if got == exp:
            correct += 1
            per_class[exp]["tp"] += 1
            by_category[cat]["correct"] += 1
            by_language[lang]["correct"] += 1
        else:
            per_class[exp]["fn"] += 1
            if got in per_class:
                per_class[got]["fp"] += 1
            errors.append({
                "id": item["id"],
                "category": cat,
                "language": lang,
                "expected": exp,
                "got": got,
                "reason": res.get("reason", ""),
            })

        if exp != "SUPPORTED":
            gold_non_supported += 1
            by_category[cat]["gold_non_supported"] += 1
            by_language[lang]["gold_non_supported"] += 1
            if got == "SUPPORTED":
                false_supported += 1
                by_category[cat]["false_supported"] += 1
                by_language[lang]["false_supported"] += 1

    f1s = []
    class_metrics = {}
    for c in CLASSES:
        tp = per_class[c]["tp"]
        fp = per_class[c]["fp"]
        fn = per_class[c]["fn"]
        prec = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        rec = tp / (tp + fn) if (tp + fn) > 0 else 0.0
        f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) > 0 else 0.0
        f1s.append(f1)
        class_metrics[c] = {
            "tp": tp,
            "fp": fp,
            "fn": fn,
            "precision": round(prec, 4),
            "recall": round(rec, 4),
            "f1": round(f1, 4),
        }

    total = len(items)
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "duration_seconds": round(time.perf_counter() - t0, 3),
        "dataset": str(dataset_path),
        "total": total,
        "correct": correct,
        "accuracy": round(correct / total, 4) if total else 0.0,
        "macro_f1": round(sum(f1s) / len(f1s), 4) if f1s else 0.0,
        "false_support": {
            "count": false_supported,
            "gold_non_supported": gold_non_supported,
            "rate": round(false_supported / gold_non_supported, 4) if gold_non_supported else 0.0,
        },
        "per_class": class_metrics,
        "by_category": dict(by_category),
        "by_language": dict(by_language),
        "errors_sample": errors[:25],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Run PRAGYA faithfulness evaluation on owner-supplied held-out set.")
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--out", type=Path, default=None, help="Optional JSON output path (outside eval/heldout/)")
    args = parser.parse_args()

    report = evaluate_heldout(args.dataset)
    text = json.dumps(report, indent=2, ensure_ascii=False)
    print(text)
    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
