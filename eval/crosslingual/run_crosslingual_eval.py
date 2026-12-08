"""
Stage 6: Cross-Lingual Retrieval Calibration Harness (MEASURE ONLY).

Evaluates eval/crosslingual/dev.jsonl (45 HI/TA/TE queries: 30 answerable + 15 near-scope unanswerable)
and eval/retrieval_eval_dataset.json (31+4 EN/multilingual queries) under 4 configurations:
  1) current (0.90 cross-script boost, no query instruction prefix)
  2) current without 0.90 boost
  3) query-side instruction prefix (documents unchanged, with 0.90 boost)
  4) query-side instruction prefix without 0.90 boost
Does NOT modify thresholds, boost, or any production setting.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Dict, List

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from rag.language_utils import detect_language
from rag.pdf_retriever import (
    KEYWORD_WEIGHT,
    SEMANTIC_TOP_K,
    SEMANTIC_WEIGHT,
    keyword_overlap,
    load_index,
    semantic_search,
)

INSTR_PREFIX = "Instruct: Given a web search query, retrieve relevant passages that answer the query\nQuery: "


def score_query(index, metadata, query: str, *, use_prefix: bool, use_boost: bool) -> Dict:
    t0 = time.perf_counter()
    embed_q = (INSTR_PREFIX + query) if use_prefix else query
    raw = semantic_search(index, embed_q, SEMANTIC_TOP_K)
    elapsed_ms = round((time.perf_counter() - t0) * 1000, 1)

    lang_info = detect_language(query)
    cross_lingual = lang_info["non_latin_ratio"] >= 0.25

    scored = []
    for vid, sem in raw:
        if vid >= len(metadata):
            continue
        item = metadata[vid]
        kw = keyword_overlap(query, item.get("text", ""))
        hyb = SEMANTIC_WEIGHT * sem + KEYWORD_WEIGHT * kw
        if use_boost and cross_lingual and kw == 0.0:
            hyb = max(hyb, 0.90 * sem)
        scored.append({
            "vector_id": vid,
            "source": item.get("source", ""),
            "page": item.get("page"),
            "pages": item.get("pages") or [item.get("page")],
            "sem": round(float(sem), 4),
            "hyb": round(float(hyb), 4),
        })
    scored.sort(key=lambda r: r["hyb"], reverse=True)
    return {"scored": scored, "latency_ms": elapsed_ms}


def summarize_config(rows: List[Dict], sem_floor: float = 0.50, hyb_floor: float = 0.40) -> Dict:
    by_lang: Dict[str, Dict] = {}
    for r in rows:
        l = r["lang"]
        st = by_lang.setdefault(l, {
            "ans_total": 0, "gold_above_floor": 0, "gold_in_top5": 0,
            "unans_total": 0, "unans_above_floor": 0, "latencies": [],
        })
        st["latencies"].append(r["latency_ms"])
        above = r["top1_sem"] >= sem_floor and r["top1_hyb"] >= hyb_floor
        if r["answerable"]:
            st["ans_total"] += 1
            if r["gold_rank"] is not None and r["gold_rank"] <= 5:
                st["gold_in_top5"] += 1
            if r["gold_sem"] is not None and r["gold_sem"] >= sem_floor and r["gold_hyb"] >= hyb_floor:
                st["gold_above_floor"] += 1
        else:
            st["unans_total"] += 1
            if above:
                st["unans_above_floor"] += 1
    out = {}
    for l, st in by_lang.items():
        out[l] = {
            "ans_total": st["ans_total"],
            "gold_in_top5": st["gold_in_top5"],
            "gold_above_floor": st["gold_above_floor"],
            "unans_total": st["unans_total"],
            "unans_above_floor": st["unans_above_floor"],
            "avg_latency_ms": round(sum(st["latencies"]) / max(1, len(st["latencies"])), 1),
        }
    return out


def threshold_sweep(rows: List[Dict]) -> List[Dict]:
    sweep = []
    for sf in (0.40, 0.45, 0.50, 0.55, 0.60):
        for hf in (0.30, 0.35, 0.40, 0.45, 0.50):
            # Abstention precision/recall: positive class = ABSTAIN (unanswerable)
            tp = fp = fn = 0
            for r in rows:
                abstain = not (r["top1_sem"] >= sf and r["top1_hyb"] >= hf)
                if not r["answerable"]:
                    if abstain:
                        tp += 1
                    else:
                        fn += 1
                else:
                    if abstain:
                        fp += 1
            prec = round(tp / (tp + fp), 4) if (tp + fp) > 0 else 0.0
            rec = round(tp / (tp + fn), 4) if (tp + fn) > 0 else 0.0
            ans_pass = sum(
                1 for r in rows if r["answerable"] and r["gold_sem"] is not None and r["gold_sem"] >= sf and r["gold_hyb"] >= hf
            )
            sweep.append({
                "sem_floor": sf, "hyb_floor": hf,
                "abstain_tp": tp, "abstain_fp": fp, "abstain_fn": fn,
                "abstain_prec": prec, "abstain_rec": rec,
                "gold_pass": ans_pass,
            })
    return sweep


def main():
    index, metadata = load_index()
    dev_rows = [
        json.loads(l)
        for l in (Path(__file__).resolve().parent / "dev.jsonl").read_text(encoding="utf-8").splitlines()
        if l.strip()
    ]

    configs = [
        ("cfg1_current", False, True),
        ("cfg2_no_boost", False, False),
        ("cfg3_prefix", True, True),
        ("cfg4_prefix_no_boost", True, False),
    ]

    results = {}
    for name, use_prefix, use_boost in configs:
        per_q = []
        for item in dev_rows:
            res = score_query(index, metadata, item["query"], use_prefix=use_prefix, use_boost=use_boost)
            sc = res["scored"]
            top1_sem = sc[0]["sem"] if sc else 0.0
            top1_hyb = sc[0]["hyb"] if sc else 0.0
            gold_rank = None
            gold_sem = None
            gold_hyb = None
            if item["answerable"]:
                for rk, cand in enumerate(sc, start=1):
                    if cand["source"] == item["gold_source"] and (
                        cand["page"] == item["gold_page"] or item["gold_page"] in cand["pages"]
                    ):
                        gold_rank = rk
                        gold_sem = cand["sem"]
                        gold_hyb = cand["hyb"]
                        break
            per_q.append({
                "id": item["id"], "lang": item["lang"], "answerable": item["answerable"],
                "top1_sem": top1_sem, "top1_hyb": top1_hyb,
                "gold_rank": gold_rank, "gold_sem": gold_sem, "gold_hyb": gold_hyb,
                "latency_ms": res["latency_ms"],
            })
        results[name] = {
            "summary_0.50_0.40": summarize_config(per_q, 0.50, 0.40),
            "sweep_highlights": [s for s in threshold_sweep(per_q) if (s["sem_floor"], s["hyb_floor"]) in {
                (0.40, 0.30), (0.45, 0.35), (0.45, 0.40), (0.50, 0.35), (0.50, 0.40), (0.55, 0.40), (0.55, 0.45), (0.60, 0.50)
            }],
        }

    # Also run 31+4 retrieval_eval_dataset.json under cfg3_prefix to verify unanswerable safety
    en_ds = json.loads((PROJECT_ROOT / "eval" / "retrieval_eval_dataset.json").read_text(encoding="utf-8"))
    en_unans = []
    en_ans_hits = 0
    en_ans_total = 0
    for item in en_ds:
        res = score_query(index, metadata, item["question"], use_prefix=True, use_boost=True)
        sc = res["scored"]
        top1_sem = sc[0]["sem"] if sc else 0.0
        top1_hyb = sc[0]["hyb"] if sc else 0.0
        if not item["answerable"]:
            en_unans.append({
                "id": item["id"], "top1_sem": top1_sem, "top1_hyb": top1_hyb,
                "above_0.50_0.40": (top1_sem >= 0.50 and top1_hyb >= 0.40),
            })
        else:
            en_ans_total += 1
            exp_docs = set(item["expected_documents"])
            exp_pages = set(item["expected_pages"])
            if any(c["source"] in exp_docs and (not exp_pages or c["page"] in exp_pages) and c["sem"] >= 0.50 and c["hyb"] >= 0.40 for c in sc[:5]):
                en_ans_hits += 1

    output = {
        "note": "Stage 6 measure-only cross-lingual dev calibration (n=10 answerable + 5 unanswerable per language; too small for final conclusion).",
        "configs": results,
        "en_eval_under_cfg3_prefix": {
            "answerable_top5_above_floor": f"{en_ans_hits}/{en_ans_total}",
            "unanswerable_4": en_unans,
        },
    }
    print(json.dumps(output, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
