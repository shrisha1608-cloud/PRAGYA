"""Serving-time document registry loader & demo-document filter policy (Stage 5)."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Dict

from backend.config import ENVIRONMENT, STATE_DIR

REGISTRY_FILE = STATE_DIR / "document_registry.json"


def load_registry(path: Path = REGISTRY_FILE) -> Dict[str, Dict]:
    p = Path(path)
    if not p.exists():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def get_document_meta(source: str, path: Path = REGISTRY_FILE) -> Dict:
    reg = load_registry(path)
    entry = reg.get(str(source or ""))
    if isinstance(entry, dict):
        return {
            "title": entry.get("title") or source,
            "publisher": entry.get("publisher") or "Unknown",
            "doc_type": entry.get("doc_type") or "official",
            "official_url": entry.get("official_url"),
            "notes": entry.get("notes") or "",
        }
    return {
        "title": source or "Untitled document",
        "publisher": "Unknown",
        "doc_type": "official",
        "official_url": None,
        "notes": "",
    }


def is_demo_document(source: str, path: Path = REGISTRY_FILE) -> bool:
    return get_document_meta(source, path=path).get("doc_type") == "demo"


def should_include_demo_docs() -> bool:
    """
    PRAGYA_INCLUDE_DEMO_DOCS defaults to False when PRAGYA_ENV=production
    and True otherwise.
    """
    raw = os.getenv("PRAGYA_INCLUDE_DEMO_DOCS")
    if raw is not None and raw.strip():
        return raw.strip().lower() in {"1", "true", "yes", "on"}
    env_mode = os.getenv("PRAGYA_ENV", ENVIRONMENT).strip().lower()
    return env_mode != "production"
