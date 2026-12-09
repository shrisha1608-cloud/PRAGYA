"""
Persistent upload job state & hardened PDF upload validation for PRAGYA.
"""

from __future__ import annotations

import json
import os
import re
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Optional

import pymupdf

from backend.config import MAX_CONCURRENT_UPLOADS, MAX_UPLOAD_BYTES, MAX_UPLOAD_PAGES, STATE_DIR

_STATE_LOCK = threading.RLock()
_UPLOAD_SEMAPHORE = threading.BoundedSemaphore(MAX_CONCURRENT_UPLOADS)
UPLOAD_STATE_FILE = STATE_DIR / "upload_status.json"

_SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._ -]+")


def sanitize_pdf_filename(raw_name: str) -> str:
    """
    Sanitize an uploaded filename to prevent path traversal and invalid characters.

    Raises ValueError if the filename is missing or not a .pdf.
    """
    base = Path(raw_name or "").name.strip()
    if not base:
        raise ValueError("Please upload a valid PDF filename.")
    cleaned = _SAFE_NAME_RE.sub("_", base).strip(". ")
    if not cleaned.lower().endswith(".pdf") or cleaned.lower() == ".pdf":
        raise ValueError("PRAGYA currently indexes PDF documents only.")
    if len(cleaned) > 180:
        stem = cleaned[:-4][:176]
        cleaned = f"{stem}.pdf"
    return cleaned


def validate_pdf_bytes(data: bytes) -> int:
    """
    Validate PDF size, magic header, and structural readability via PyMuPDF.

    Returns the page count if valid, or raises ValueError.
    """
    if not data:
        raise ValueError("Uploaded PDF file is empty.")
    if len(data) > MAX_UPLOAD_BYTES:
        max_mb = MAX_UPLOAD_BYTES // (1024 * 1024)
        raise ValueError(f"Uploaded PDF exceeds the maximum allowed size of {max_mb} MB.")
    if not data.lstrip().startswith(b"%PDF-"):
        raise ValueError("Uploaded file does not have a valid PDF signature.")
    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
        try:
            if doc.is_encrypted:
                raise ValueError("Encrypted or password-protected PDF documents are not supported.")
            page_count = len(doc)
        finally:
            doc.close()
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError("Uploaded file is not a readable PDF document.") from exc
    if page_count <= 0:
        raise ValueError("Uploaded PDF contains no pages.")
    if page_count > MAX_UPLOAD_PAGES:
        raise ValueError(f"Uploaded PDF exceeds the maximum allowed page limit of {MAX_UPLOAD_PAGES} pages.")
    return page_count


def resolve_versioned_filename(upload_dir: Path, filename: str) -> str:
    """Generate a non-colliding versioned filename when a duplicate already exists."""
    target = upload_dir / filename
    if not target.exists():
        return filename
    stem = filename[:-4]
    counter = 2
    while True:
        candidate = f"{stem}_v{counter}.pdf"
        if not (upload_dir / candidate).exists():
            return candidate
        counter += 1


def _load_state() -> Dict[str, Dict]:
    path = Path(UPLOAD_STATE_FILE)
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _save_state(state: Dict[str, Dict]) -> None:
    path = Path(UPLOAD_STATE_FILE)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(state, handle, indent=2, ensure_ascii=False)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)


def get_all_upload_states() -> Dict[str, Dict]:
    with _STATE_LOCK:
        return _load_state()


def get_upload_state(filename: str) -> Optional[Dict]:
    with _STATE_LOCK:
        return _load_state().get(filename)


def set_upload_state(filename: str, updates: Dict) -> Dict:
    with _STATE_LOCK:
        state = _load_state()
        entry = state.get(filename, {})
        entry.update(updates)
        entry.setdefault("updated_at", datetime.now(timezone.utc).isoformat())
        state[filename] = entry
        _save_state(state)
        return dict(entry)


def acquire_upload_slot(timeout: float = 0.1) -> bool:
    return _UPLOAD_SEMAPHORE.acquire(timeout=timeout)


def release_upload_slot() -> None:
    _UPLOAD_SEMAPHORE.release()
