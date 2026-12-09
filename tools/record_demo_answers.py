"""
Precompute 10 owner-supplied questions into verified, "Pre-verified example" cached answers.

Runs PRAGYA's real retrieval + claim-first verification pipeline (never fabricates answers)
and writes a generation-tagged JSON cache file where every entry carries:
    * "label": "Pre-verified example"
    * "pre_verified_example": True
    * "cached": True
    * full server-verified claims, quotes, sids, and verification_summary

Usage:
    python tools/record_demo_answers.py
    python tools/record_demo_answers.py --questions-file my_10_questions.json --output data/state/demo_answers.json

Supported --questions-file formats:
    * JSON array of strings: ["Question 1?", ...]
    * JSON array of objects: [{"question": "...", "language": "en"}, ...]
    * JSONL (one JSON object per line with "question" and optional "language")
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from rag.pdf_vector_store import get_index_health
from reasoning.pragya_engine import analyze, clear_answer_cache, translate_verified_claims

DEFAULT_10_QUESTIONS: List[Dict[str, str]] = [
    {"language": "en", "question": "What did the NTA High-Level Committee recommend for computer-based testing?"},
    {"language": "en", "question": "When was the NTA High-Level Committee of Experts report submitted to the Ministry of Education?"},
    {"language": "en", "question": "What is DIGI-EXAM recommended by the NTA committee?"},
    {"language": "en", "question": "What are the recommendations for Mobile Testing Centres in the NTA report?"},
    {"language": "en", "question": "What are the key findings on school education access in India?"},
    {"language": "en", "question": "What challenges in school infrastructure and teacher availability are reported in India?"},
    {"language": "en", "question": "What does the NITI Aayog report state about SC secondary enrolment in Figure 3.29?"},
    {"language": "en", "question": "Compare education reform recommendations across the NITI Aayog report and the NTA committee report."},
    {"language": "hi", "question": "भारत में स्कूली शिक्षा और नामांकन के बारे में मुख्य निष्कर्ष क्या हैं?"},
    {"language": "en", "question": "What is the current GDP growth forecast of Brazil for 2027?"},
]


def load_questions(path: Optional[Path], limit: int = 10) -> List[Dict[str, str]]:
    """Load up to `limit` owner-supplied questions from JSON/JSONL, or use defaults."""
    if path is None:
        return list(DEFAULT_10_QUESTIONS[:limit])

    raw = path.read_text(encoding="utf-8").strip()
    if not raw:
        raise ValueError(f"Questions file is empty: {path}")

    items: List = []
    if raw.startswith("["):
        items = json.loads(raw)
    else:
        for line in raw.splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                items.append(json.loads(line))

    parsed: List[Dict[str, str]] = []
    for item in items[:limit]:
        if isinstance(item, str):
            q, lang = item.strip(), "en"
        elif isinstance(item, dict):
            q = str(item.get("question") or "").strip()
            lang = str(item.get("language") or "en").strip().lower()
        else:
            continue
        if q:
            parsed.append({"question": q, "language": lang})
    if not parsed:
        raise ValueError(f"No valid questions found in {path}")
    return parsed


def record_demo_answers(
    *,
    questions: List[Dict[str, str]],
    output_path: Path,
    include_translation: bool = True,
) -> dict:
    """Execute the real PRAGYA pipeline for each question and persist labeled pre-verified examples."""
    clear_answer_cache()
    health = get_index_health()
    entries = []

    for idx, item in enumerate(questions, start=1):
        q = item["question"]
        lang = item.get("language", "en")
        t0 = time.perf_counter()
        result = analyze(q, language=lang, user_id="demo_recorder")
        elapsed_p1 = round(time.perf_counter() - t0, 3)

        translation = None
        elapsed_p2 = 0.0
        if include_translation and lang != "en" and result.get("answer_id") and result.get("displayed_claims"):
            t1 = time.perf_counter()
            translation = translate_verified_claims(result["answer_id"], lang, user_id="demo_recorder")
            elapsed_p2 = round(time.perf_counter() - t1, 3)

        result["pre_verified_example"] = True
        result["label"] = "Pre-verified example"
        result["cached"] = True

        entries.append({
            "index": idx,
            "question": q,
            "normalized_question": " ".join(q.lower().split()),
            "language": lang,
            "label": "Pre-verified example",
            "pre_verified_example": True,
            "cached": True,
            "index_generation": health.get("generation"),
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "elapsed_p1_sec": elapsed_p1,
            "elapsed_p2_sec": elapsed_p2,
            "overall_status": result.get("overall_status"),
            "displayed_claims_count": len(result.get("displayed_claims") or []),
            "withheld_claims_count": len(result.get("withheld_claims") or []),
            "result": result,
            "translation": translation,
        })

    payload = {
        "label": "Pre-verified example",
        "pre_verified_example": True,
        "index_generation": health.get("generation"),
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "count": len(entries),
        "examples": entries,
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Record 10 owner-supplied questions into verified 'Pre-verified example' cached answers."
    )
    parser.add_argument("--questions-file", type=Path, default=None, help="Optional JSON or JSONL file of questions")
    parser.add_argument("--limit", type=int, default=10, help="Max questions to record (default: 10)")
    parser.add_argument(
        "--output",
        type=Path,
        default=PROJECT_ROOT / "data" / "state" / "demo_answers.json",
    )
    parser.add_argument("--no-translate", action="store_true", help="Skip Pass 2 translation for non-English questions")
    args = parser.parse_args()

    questions = load_questions(args.questions_file, limit=args.limit)
    payload = record_demo_answers(
        questions=questions,
        output_path=args.output,
        include_translation=not args.no_translate,
    )
    print(
        json.dumps(
            {
                "output": str(args.output),
                "index_generation": payload["index_generation"],
                "count": payload["count"],
                "statuses": [e["overall_status"] for e in payload["examples"]],
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
