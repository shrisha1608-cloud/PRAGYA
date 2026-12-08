"""
Generate pre-verified demo answers by running PRAGYA's real retrieval + verification pipeline.

Usage:
    python tools/build_demo_answers.py
    python tools/build_demo_answers.py --output data/state/demo_answers.json

Every saved entry is produced by the live verification pipeline (never hand-written)
and explicitly labeled with `"pre_verified_example": True` and `"label": "Pre-verified example"`.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from rag.pdf_vector_store import get_index_health
from reasoning.pragya_engine import analyze, clear_answer_cache

DEFAULT_DEMO_QUESTIONS = [
    ("en", "What are the key findings on school education access in the indexed reports?"),
    ("en", "What did the NTA High-Level Committee recommend for computer-based testing?"),
    ("en", "What teacher training or infrastructure gaps are documented?"),
]


def build_demo_answers(output_path: Path) -> dict:
    clear_answer_cache()
    health = get_index_health()
    entries = []
    for lang, question in DEFAULT_DEMO_QUESTIONS:
        t0 = time.perf_counter()
        result = analyze(question, language=lang, user_id="demo_builder")
        elapsed_s = round(time.perf_counter() - t0, 2)
        result["pre_verified_example"] = True
        result["label"] = "Pre-verified example"
        entries.append({
            "question": question,
            "language": lang,
            "label": "Pre-verified example",
            "pre_verified_example": True,
            "generation": health.get("generation"),
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "elapsed_seconds": elapsed_s,
            "overall_status": result.get("overall_status"),
            "result": result,
        })

    payload = {
        "label": "Pre-verified example",
        "index_generation": health.get("generation"),
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "count": len(entries),
        "examples": entries,
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description="Build pre-verified demo answers from the live PRAGYA pipeline.")
    parser.add_argument(
        "--output",
        type=Path,
        default=PROJECT_ROOT / "data" / "state" / "demo_answers.json",
    )
    args = parser.parse_args()
    payload = build_demo_answers(args.output)
    summary = {
        "output": str(args.output),
        "index_generation": payload["index_generation"],
        "count": payload["count"],
        "statuses": [e["overall_status"] for e in payload["examples"]],
    }
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
