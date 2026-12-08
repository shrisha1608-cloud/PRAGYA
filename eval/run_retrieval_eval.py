"""
PRAGYA V3 Reproducible Retrieval Evaluation Harness.

Evaluates Recall@1, Recall@3, Recall@5, MRR, document accuracy, page accuracy,
abstention accuracy, per-category metrics, and per-language metrics (EN, HI, TA, TE, code-mixed).
Persists genuine offline evaluation results to data/state/eval_report.json.
"""

from __future__ import annotations

import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from rag.pdf_retriever import search_with_diagnostics
from rag.pdf_vector_store import get_index_health

DATASET_PATH = PROJECT_ROOT / "eval" / "retrieval_eval_dataset.json"
REPORT_PATH = PROJECT_ROOT / "data" / "state" / "eval_report.json"


def run_evaluation(dataset_path: Path = DATASET_PATH, save_report: bool = True) -> dict:
    items = json.loads(dataset_path.read_text(encoding="utf-8"))
    started = time.perf_counter()

    answerable_items = [q for q in items if q["answerable"]]
    unanswerable_items = [q for q in items if not q["answerable"]]

    r1_hits = 0
    r3_hits = 0
    r5_hits = 0
    mrr_sum = 0.0
    doc_hits = 0
    page_hits = 0
    abstention_hits = 0

    by_lang: dict[str, dict] = {}
    by_category: dict[str, dict] = {}
    failures: list[dict] = []
    per_question: list[dict] = []

    for item in items:
        q_start = time.perf_counter()
        diag = search_with_diagnostics(item["question"], top_k=5, enable_rewrite=False)
        latency_ms = round((time.perf_counter() - q_start) * 1000, 1)
        results = diag["results"]

        lang = item["language"]
        cat = item["category"]
        by_lang.setdefault(lang, {"total": 0, "answerable": 0, "r1": 0, "r3": 0, "r5": 0, "mrr_sum": 0.0})
        by_category.setdefault(cat, {"total": 0, "passed": 0})
        by_lang[lang]["total"] += 1
        by_category[cat]["total"] += 1

        if not item["answerable"]:
            abstained = diag["status"] in {"NO_RELEVANT_EVIDENCE", "NO_INDEX", "NO_DOCUMENTS"} or len(results) == 0
            if abstained:
                abstention_hits += 1
                by_category[cat]["passed"] += 1
            else:
                failures.append({
                    "id": item["id"],
                    "category": cat,
                    "question": item["question"],
                    "issue": "failed_to_abstain",
                    "top_result": results[0]["source"],
                    "top_score": results[0]["hybrid_score"],
                })
            per_question.append({
                "id": item["id"],
                "category": cat,
                "language": lang,
                "answerable": False,
                "abstained": abstained,
                "retrieval_status": diag["status"],
                "latency_ms": latency_ms,
            })
            continue

        by_lang[lang]["answerable"] += 1
        expected_docs = set(item["expected_documents"])
        expected_pages = set(item["expected_pages"])

        retrieved_docs = [r["source"] for r in results]
        retrieved_pages = [r["page"] for r in results if r.get("page") is not None]

        # A hit at rank k means a retrieved result matches expected doc (and expected page when single-doc)
        first_rank = None
        for rank, res in enumerate(results, start=1):
            doc_ok = res["source"] in expected_docs
            page_ok = (not expected_pages) or (res.get("page") in expected_pages)
            if doc_ok and page_ok:
                first_rank = rank
                break

        # Fallback: check document-only hit
        doc_match = bool(expected_docs & set(retrieved_docs))
        page_match = bool(expected_pages & set(retrieved_pages)) if expected_pages else True

        if doc_match:
            doc_hits += 1
        if doc_match and page_match:
            page_hits += 1

        hit1 = first_rank == 1
        hit3 = first_rank is not None and first_rank <= 3
        hit5 = first_rank is not None and first_rank <= 5
        rr = (1.0 / first_rank) if first_rank is not None else 0.0

        r1_hits += int(hit1)
        r3_hits += int(hit3)
        r5_hits += int(hit5)
        mrr_sum += rr

        by_lang[lang]["r1"] += int(hit1)
        by_lang[lang]["r3"] += int(hit3)
        by_lang[lang]["r5"] += int(hit5)
        by_lang[lang]["mrr_sum"] += rr

        if hit5:
            by_category[cat]["passed"] += 1
        else:
            failures.append({
                "id": item["id"],
                "category": cat,
                "language": lang,
                "question": item["question"],
                "expected_documents": item["expected_documents"],
                "expected_pages": item["expected_pages"],
                "retrieved": [(r["source"], r["page"], r["hybrid_score"]) for r in results[:3]],
                "retrieval_status": diag["status"],
            })

        per_question.append({
            "id": item["id"],
            "category": cat,
            "language": lang,
            "answerable": True,
            "first_rank": first_rank,
            "doc_match": doc_match,
            "page_match": page_match,
            "top_score": results[0]["hybrid_score"] if results else None,
            "latency_ms": latency_ms,
        })

    n_ans = max(1, len(answerable_items))
    n_unans = max(1, len(unanswerable_items))

    lang_summary = {}
    for code, stats in by_lang.items():
        na = max(1, stats["answerable"])
        lang_summary[code] = {
            "total": stats["total"],
            "answerable": stats["answerable"],
            "recall_at_1": round(stats["r1"] / na, 4),
            "recall_at_3": round(stats["r3"] / na, 4),
            "recall_at_5": round(stats["r5"] / na, 4),
            "mrr": round(stats["mrr_sum"] / na, 4),
        }

    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "duration_seconds": round(time.perf_counter() - started, 2),
        "dataset_size": len(items),
        "answerable_count": len(answerable_items),
        "unanswerable_count": len(unanswerable_items),
        "index_health": get_index_health(),
        "metrics": {
            "recall_at_1": round(r1_hits / n_ans, 4),
            "recall_at_3": round(r3_hits / n_ans, 4),
            "recall_at_5": round(r5_hits / n_ans, 4),
            "mrr": round(mrr_sum / n_ans, 4),
            "document_accuracy": round(doc_hits / n_ans, 4),
            "page_accuracy": round(page_hits / n_ans, 4),
            "abstention_accuracy": round(abstention_hits / n_unans, 4),
        },
        "by_language": lang_summary,
        "by_category": by_category,
        "failure_count": len(failures),
        "failures": failures,
        "per_question": per_question,
    }

    if save_report:
        REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
        REPORT_PATH.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    return report


if __name__ == "__main__":
    rep = run_evaluation()
    print(json.dumps({k: v for k, v in rep.items() if k != "per_question"}, indent=2, ensure_ascii=False))
