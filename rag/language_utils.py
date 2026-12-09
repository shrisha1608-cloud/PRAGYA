"""Unicode script-based language detection & code-mixed query utilities for PRAGYA."""

from __future__ import annotations

import re
from typing import Dict

_DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")
_TAMIL_RE = re.compile(r"[\u0B80-\u0BFF]")
_TELUGU_RE = re.compile(r"[\u0C00-\u0C7F]")
_LATIN_RE = re.compile(r"[A-Za-z]")

# Common Romanized Hindi/Tamil/Telugu function words for code-mixed detection
_ROMANIZED_INDIC_WORDS = {
    "kya", "mein", "hai", "hain", "aur", "ke", "baare", "kaise", "kyun", "kahan",
    "enna", "epdi", "solludhu", "irukku", "palli", "maanaavargal",
    "enti", "ela", "cheppandi", "gurinchi", "unnayi",
}

LANGUAGE_DISPLAY = {
    "en": "English",
    "hi": "Hindi (Devanagari script)",
    "ta": "Tamil",
    "te": "Telugu",
}


def detect_language(text: str) -> Dict:
    """
    Detect dominant language among {en, hi, ta, te} and whether query is code-mixed.

    Returns:
        {
            "language": "en" | "hi" | "ta" | "te",
            "is_code_mixed": bool,
            "non_latin_ratio": float,
        }
    """
    s = (text or "").strip()
    if not s:
        return {"language": "en", "is_code_mixed": False, "non_latin_ratio": 0.0}

    dev = len(_DEVANAGARI_RE.findall(s))
    tam = len(_TAMIL_RE.findall(s))
    tel = len(_TELUGU_RE.findall(s))
    lat = len(_LATIN_RE.findall(s))

    indic_total = dev + tam + tel
    alpha_total = indic_total + lat
    non_latin_ratio = (indic_total / alpha_total) if alpha_total > 0 else 0.0

    if indic_total > 0:
        counts = {"hi": dev, "ta": tam, "te": tel}
        dominant = max(counts, key=counts.get)
        is_code_mixed = lat >= 4 and indic_total >= 4
        # 4c: Require a meaningful non-Latin ratio (>= 0.20) so a stray Indic word does not flip an English query
        resolved_lang = dominant if non_latin_ratio >= 0.20 else "en"
        return {
            "language": resolved_lang,
            "is_code_mixed": is_code_mixed,
            "non_latin_ratio": round(non_latin_ratio, 4),
        }

    # Check Romanized code-mixed queries (e.g. Hinglish / Tanglish)
    words = set(re.findall(r"[a-z]+", s.lower()))
    indic_hits = words & _ROMANIZED_INDIC_WORDS
    if len(indic_hits) >= 2:
        return {
            "language": "en",
            "is_code_mixed": True,
            "non_latin_ratio": 0.0,
        }

    return {"language": "en", "is_code_mixed": False, "non_latin_ratio": 0.0}


def is_cross_document_query(text: str) -> bool:
    """Detect whether a query asks to compare or synthesize across multiple documents."""
    q = (text or "").lower()
    markers = (
        "compare", "comparison", "difference", "differences", "similarities",
        "across", "both reports", "both documents", "multiple reports",
        "versus", " vs ", "between the ", "contrast", "combined",
        "तुलना", "अंतर", "ஒப்பீடு", "வேறுபாடு", "పోలిక", "తేడా",
    )
    return any(m in q for m in markers)
