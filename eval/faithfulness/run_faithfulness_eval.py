"""
PRAGYA Faithfulness / Claim-Validator Evaluation Harness (Dev Set).

Evaluates rag.evidence_validator on eval/faithfulness/dev.jsonl.
Reports exact counts (not confidence claims) for:
  - Per-class precision, recall, F1, and macro-F1
  - Overall and per-category false-support rate (gold != SUPPORTED predicted SUPPORTED)
  - Paraphrase recall (valid_paraphrase predicted SUPPORTED or PARTIALLY_SUPPORTED)
  - Breakdowns by language and category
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

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from rag.evidence_validator import validate_claim, validate_evidence

CLASSES = ("SUPPORTED", "PARTIALLY_SUPPORTED", "CONTRADICTED", "UNSUPPORTED")
DEFAULT_DATASET = Path(__file__).resolve().parent / "dev.jsonl"


def load_jsonl(path: Path) -> List[Dict]:
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            rows.append(json.loads(line))
    return rows


def evaluate(
    dataset_path: Path = DEFAULT_DATASET,
    *,
    use_llm_entailment: bool = False,
    use_embeddings: bool = False,
) -> Dict:
    rows = load_jsonl(dataset_path)
    started = time.perf_counter()

    tp = {c: 0 for c in CLASSES}
    fp = {c: 0 for c in CLASSES}
    fn = {c: 0 for c in CLASSES}

    by_category: Dict[str, Dict] = defaultdict(lambda: {
        "total": 0, "correct": 0, "gold_non_supported": 0, "false_supported": 0,
    })
    by_lang: Dict[str, Dict] = defaultdict(lambda: {
        "total": 0, "correct": 0, "gold_non_supported": 0, "false_supported": 0,
    })

    gold_non_supported_total = 0
    false_supported_total = 0
    paraphrase_total = 0
    paraphrase_recalled = 0
    per_item = []

    for row in rows:
        claim = row["claim"]
        passage = row["passage"]
        gold = row["expected_status"]
        cat = row["category"]
        lang = row["lang"]

        if isinstance(passage, list):
            res = validate_claim(
                claim,
                passage,
                use_llm_entailment=use_llm_entailment,
                **({"use_embeddings": use_embeddings} if "use_embeddings" in validate_claim.__code__.co_varnames else {}),
            )
            pred = res["status"]
            reason = res.get("reason", "")
        else:
            if use_embeddings and "use_embeddings" in validate_claim.__code__.co_varnames:
                res = validate_claim(
                    claim,
                    [{"source": row["source"], "page": row["page"], "chunk_id": 0, "text": passage}],
                    use_llm_entailment=use_llm_entailment,
                    use_embeddings=True,
                )
            else:
                res = validate_evidence(claim, passage, use_llm_entailment=use_llm_entailment)
            pred = res["status"]
            reason = res.get("reason", "")

        correct = pred == gold
        if correct:
            tp[gold] += 1
        else:
            if pred in fp:
                fp[pred] += 1
            if gold in fn:
                fn[gold] += 1

        by_category[cat]["total"] += 1
        by_lang[lang]["total"] += 1
        if correct:
            by_category[cat]["correct"] += 1
            by_lang[lang]["correct"] += 1

        if gold != "SUPPORTED":
            gold_non_supported_total += 1
            by_category[cat]["gold_non_supported"] += 1
            by_lang[lang]["gold_non_supported"] += 1
            if pred == "SUPPORTED":
                false_supported_total += 1
                by_category[cat]["false_supported"] += 1
                by_lang[lang]["false_supported"] += 1

        if cat == "valid_paraphrase":
            paraphrase_total += 1
            if pred in {"SUPPORTED", "PARTIALLY_SUPPORTED"}:
                paraphrase_recalled += 1

        per_item.append({
            "id": row["id"],
            "lang": lang,
            "category": cat,
            "passage_origin": row.get("passage_origin", "unknown"),
            "gold": gold,
            "pred": pred,
            "correct": correct,
            "reason": reason,
        })

    per_class = {}
    f1s = []
    for c in CLASSES:
        prec = tp[c] / (tp[c] + fp[c]) if (tp[c] + fp[c]) > 0 else 0.0
        rec = tp[c] / (tp[c] + fn[c]) if (tp[c] + fn[c]) > 0 else 0.0
        f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) > 0 else 0.0
        f1s.append(f1)
        per_class[c] = {
            "tp": tp[c], "fp": fp[c], "fn": fn[c],
            "precision": round(prec, 4),
            "recall": round(rec, 4),
            "f1": round(f1, 4),
        }

    total_correct = sum(tp.values())
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "duration_seconds": round(time.perf_counter() - started, 3),
        "dataset": str(dataset_path.name),
        "use_llm_entailment": use_llm_entailment,
        "use_embeddings": use_embeddings,
        "note": "Dev-set metrics are for debugging only, not generalization evidence.",
        "total": len(rows),
        "correct": total_correct,
        "accuracy": round(total_correct / max(1, len(rows)), 4),
        "macro_f1": round(sum(f1s) / len(CLASSES), 4),
        "false_support": {
            "count": false_supported_total,
            "gold_non_supported": gold_non_supported_total,
            "rate": round(false_supported_total / max(1, gold_non_supported_total), 4),
        },
        "paraphrase_recall": {
            "recalled": paraphrase_recalled,
            "total": paraphrase_total,
            "rate": round(paraphrase_recalled / max(1, paraphrase_total), 4),
        },
        "per_class": per_class,
        "by_category": dict(by_category),
        "by_language": dict(by_lang),
        "per_item": per_item,
    }


def main():
    parser = argparse.ArgumentParser(description="Run PRAGYA faithfulness dev evaluation.")
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--use-llm", action="store_true")
    parser.add_argument("--use-embeddings", action="store_true")
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args()

    report = evaluate(args.dataset, use_llm_entailment=args.use_llm, use_embeddings=args.use_embeddings)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    summary = {k: v for k, v in report.items() if k != "per_item"}
    print(json.dumps(summary, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
