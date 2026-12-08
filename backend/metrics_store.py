"""
Genuine live operational telemetry & offline evaluation loader for PRAGYA V3.

Strictly separates live runtime metrics (persisted in data/state/runtime_metrics.json)
from offline benchmark evaluation results (data/state/eval_report.json).
Never fabricates metrics.
"""

from __future__ import annotations

import json
import os
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Optional

from backend.config import STATE_DIR

_LOCK = threading.RLock()
RUNTIME_METRICS_FILE = STATE_DIR / "runtime_metrics.json"
EVAL_REPORT_FILE = STATE_DIR / "eval_report.json"


def _empty_runtime() -> Dict:
    return {
        "updated_at": None,
        "retrieval": {
            "total_queries": 0,
            "successful_retrievals": 0,
            "abstentions": 0,
            "failures": 0,
        },
        "claims": {
            "total_validated": 0,
            "supported": 0,
            "partially_supported": 0,
            "contradicted": 0,
            "unsupported": 0,
        },
        "citations": {
            "verified": 0,
            "rejected": 0,
        },
        "latency": {
            "ask_count": 0,
            "ask_total_ms": 0.0,
        },
    }


def _load_runtime() -> Dict:
    path = Path(RUNTIME_METRICS_FILE)
    if not path.exists():
        return _empty_runtime()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and "retrieval" in data:
            return data
    except (OSError, json.JSONDecodeError):
        pass
    return _empty_runtime()


def _save_runtime(data: Dict) -> None:
    path = Path(RUNTIME_METRICS_FILE)
    path.parent.mkdir(parents=True, exist_ok=True)
    data["updated_at"] = datetime.now(timezone.utc).isoformat()
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2, ensure_ascii=False)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)


def record_retrieval(status: str, *, failed: bool = False) -> None:
    with _LOCK:
        m = _load_runtime()
        m["retrieval"]["total_queries"] += 1
        if failed:
            m["retrieval"]["failures"] += 1
        elif status == "OK":
            m["retrieval"]["successful_retrievals"] += 1
        elif status in {"NO_RELEVANT_EVIDENCE", "NO_INDEX", "NO_DOCUMENTS"}:
            m["retrieval"]["abstentions"] += 1
        _save_runtime(m)


def record_ask_outcome(result: Dict, latency_ms: float) -> None:
    with _LOCK:
        m = _load_runtime()
        m["retrieval"]["total_queries"] += 1
        overall = str(result.get("overall_status", "")).upper()
        if overall == "GENERATION_UNAVAILABLE":
            m["retrieval"]["failures"] += 1
        elif result.get("abstained") or overall in {
            "NO_RELEVANT_EVIDENCE",
            "NO_INDEX",
            "NO_DOCUMENTS",
            "ABSTAINED_NO_VERIFIED_CLAIMS",
        }:
            m["retrieval"]["abstentions"] += 1
        else:
            m["retrieval"]["successful_retrievals"] += 1

        ver = result.get("verification") or {}
        m["citations"]["verified"] += int(ver.get("verified_evidence_count", len(result.get("evidence") or [])))
        m["citations"]["rejected"] += int(ver.get("rejected_citations", 0))

        for claim in result.get("claims") or []:
            st = str(claim.get("status", "UNSUPPORTED")).upper()
            m["claims"]["total_validated"] += 1
            if st == "SUPPORTED":
                m["claims"]["supported"] += 1
            elif st == "PARTIALLY_SUPPORTED":
                m["claims"]["partially_supported"] += 1
            elif st == "CONTRADICTED":
                m["claims"]["contradicted"] += 1
            else:
                m["claims"]["unsupported"] += 1

        m["latency"]["ask_count"] += 1
        m["latency"]["ask_total_ms"] = round(m["latency"]["ask_total_ms"] + float(latency_ms), 2)
        _save_runtime(m)


def record_claim_validation(status: str) -> None:
    with _LOCK:
        m = _load_runtime()
        st = str(status or "UNSUPPORTED").upper()
        m["claims"]["total_validated"] += 1
        if st == "SUPPORTED":
            m["claims"]["supported"] += 1
        elif st == "PARTIALLY_SUPPORTED":
            m["claims"]["partially_supported"] += 1
        elif st == "CONTRADICTED":
            m["claims"]["contradicted"] += 1
        else:
            m["claims"]["unsupported"] += 1
        _save_runtime(m)


def get_live_metrics() -> Dict:
    with _LOCK:
        m = _load_runtime()
        ask_count = m["latency"]["ask_count"]
        avg_ms = round(m["latency"]["ask_total_ms"] / ask_count, 1) if ask_count > 0 else None
        total_q = m["retrieval"]["total_queries"]
        abstention_rate = round(m["retrieval"]["abstentions"] / total_q, 4) if total_q > 0 else None
        success_rate = round(m["retrieval"]["successful_retrievals"] / total_q, 4) if total_q > 0 else None
        return {
            **m,
            "derived": {
                "avg_ask_latency_ms": avg_ms,
                "retrieval_success_rate": success_rate,
                "abstention_rate": abstention_rate,
            },
        }


def get_offline_eval_report() -> Optional[Dict]:
    path = Path(EVAL_REPORT_FILE)
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and "metrics" in data:
            return {k: v for k, v in data.items() if k != "per_question"}
    except (OSError, json.JSONDecodeError):
        pass
    return None
