"""
Serving-time text-quality guard (3A) and sentence-level evidence packager (3B) for PRAGYA.

Uses the exact same garble measure as the Stage 1 C1 census (control chars 0x01-0x1F
excluding \\n, \\t, \\r, plus shifted-range tokens containing control chars or 'Þ').
Never modifies the FAISS index or stored metadata.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Dict, List, Set, Tuple

from rag.evidence_validator import tokenize

# Abbreviations and prefixes that must NOT trigger sentence splits
_PROTECTED_ABBREVS = (
    "no", "dr", "mr", "mrs", "ms", "prof", "sr", "jr",
    "fig", "figs", "sec", "ch", "vol", "pp", "pg",
    "e.g", "i.e", "etc", "vs", "v", "rs", "approx", "govt", "dept",
)

_ABBREV_RE = re.compile(
    r"\b(" + "|".join(re.escape(a) for a in _PROTECTED_ABBREVS) + r")\.",
    re.IGNORECASE,
)
# Numbered recommendation/clause prefixes like "R.7", "A.1", "4.1.3", or initials like "I.V." / "U.P."
_INITIAL_RE = re.compile(r"\b([A-Za-z])\.(?=\s*[A-Za-z0-9])")
_DECIMAL_RE = re.compile(r"(\d)\.(\d)")
_SENTENCE_BOUNDARY_RE = re.compile(r"(?<=[.!?।॥])\s+")

_DOT_PLACEHOLDER = "\uE000"


def has_control_chars(text: str) -> bool:
    """Return True if text contains non-whitespace ASCII control chars (0x01-0x1F excl \\n\\t\\r) or 'Þ'."""
    if not text:
        return False
    return any((0x01 <= ord(c) <= 0x1F and c not in "\n\t\r") or c == "Þ" for c in text)


def garble_ratio(text: str) -> float:
    """
    Compute the C1 garble ratio: fraction of characters belonging to space-separated
    tokens that contain control characters (0x01-0x1F excl \\n\\t\\r) or 'Þ'.
    """
    if not text:
        return 0.0
    shifted_chars = 0
    for tok in text.split(" "):
        if has_control_chars(tok):
            shifted_chars += len(tok)
    return shifted_chars / len(text)


def is_garbled_sentence(sentence: str) -> bool:
    """Exclude any sentence containing control characters or garble_ratio >= 0.10."""
    return has_control_chars(sentence) or garble_ratio(sentence) >= 0.10


_CAPTION_RE = re.compile(
    r"^(?:figure|fig\.?|table|chart|map|box|annexure|appendix|chapter|section|part)\s*[\dIVXLC]+(?:\.[\dA-Za-z]+)?\s*[:\-–—.]?",
    re.IGNORECASE,
)


def is_heading_or_short(text: str) -> bool:
    """
    Return True if a sentence is heading-only, a bare figure/table caption, or
    too short to serve as sole factual evidence for a claim.
    """
    if not text or not text.strip():
        return True
    s = re.sub(r"\s+", " ", text).strip()
    words = [w for w in re.split(r"\s+", s) if w]
    alpha_words = [w for w in words if any(unicodedata.category(ch).startswith("L") for ch in w)]

    # Very short fragments (< 4 alphabetic words or < 25 chars without a digit/number)
    has_digit = any(ch.isdigit() for ch in s)
    if len(alpha_words) < 4:
        return True
    if len(s) < 25 and not has_digit:
        return True

    # ALL-CAPS titles/headings (e.g. "SCHOOL EDUCATION IN INDIA: A TEMPORAL ANALYSIS")
    latin_letters = [ch for ch in s if "A" <= ch <= "Z" or "a" <= ch <= "z"]
    if latin_letters and sum(1 for ch in latin_letters if "A" <= ch <= "Z") / len(latin_letters) >= 0.85:
        return True

    # Bare figure/table/chapter captions without substantive body text
    if _CAPTION_RE.match(s) and len(words) <= 10:
        return True

    # Short Title-Case heading with no terminal sentence punctuation and no digits
    if not s.endswith((".", "?", "!", "।", "॥")) and not has_digit and len(words) <= 10:
        cap_words = sum(1 for w in alpha_words if w[0].isupper())
        if alpha_words and cap_words / len(alpha_words) >= 0.70:
            return True

    return False


def is_garbled_chunk(text: str) -> bool:
    """Flag a retrieved chunk if garble_ratio >= 0.30."""
    return garble_ratio(text) >= 0.30


def split_sentences_smart(text: str) -> List[str]:
    """
    Split text into sentences on . ? ! । ॥ while protecting decimals (81.5),
    year ranges (2024-25), abbreviations (No., Dr., Fig., e.g., i.e., etc., Rs.),
    and initials (I.V., U.P., R.7).
    """
    if not text or not text.strip():
        return []

    cleaned = re.sub(r"\s+", " ", text.replace("\r\n", "\n").replace("\r", "\n")).strip()
    if not cleaned:
        return []

    # Protect decimals, abbreviations, and single-letter initials
    protected = _DECIMAL_RE.sub(rf"\1{_DOT_PLACEHOLDER}\2", cleaned)
    # Handle multi-dot abbreviations e.g. / i.e. first
    protected = re.sub(r"\b(e)\.(\s*g)\.", rf"\1{_DOT_PLACEHOLDER}\2{_DOT_PLACEHOLDER}", protected, flags=re.IGNORECASE)
    protected = re.sub(r"\b(i)\.(\s*e)\.", rf"\1{_DOT_PLACEHOLDER}\2{_DOT_PLACEHOLDER}", protected, flags=re.IGNORECASE)
    protected = _ABBREV_RE.sub(rf"\1{_DOT_PLACEHOLDER}", protected)
    # Run initial protection twice to catch consecutive initials like I.V. or U.P.
    protected = _INITIAL_RE.sub(rf"\1{_DOT_PLACEHOLDER}", protected)
    protected = _INITIAL_RE.sub(rf"\1{_DOT_PLACEHOLDER}", protected)

    raw_parts = _SENTENCE_BOUNDARY_RE.split(protected)
    sentences: List[str] = []
    for part in raw_parts:
        restored = part.replace(_DOT_PLACEHOLDER, ".").strip()
        if restored:
            sentences.append(restored)
    return sentences if sentences else [cleaned]


def _lexical_overlap_score(query_tokens: Set[str], sentence: str) -> float:
    if not query_tokens:
        return 0.0
    sent_tokens = set(tokenize(sentence))
    if not sent_tokens:
        return 0.0
    return len(query_tokens & sent_tokens) / len(query_tokens)


def package_sentences(
    retrieved_chunks: List[Dict],
    query: str,
    *,
    max_chars: int = 2400,
    non_latin: bool = False,
    wants_multi_doc: bool = False,
) -> Tuple[List[Dict], Dict[str, Dict], Dict]:
    """
    Split retrieved chunks into ID-tagged sentences (c<chunk_id>.s<n>), filter garbled
    sentences (3A), and pack the best windows within max_chars budget (3B).

    Returns:
        (selected_sentences, sentence_by_sid, text_quality)
    """
    excluded_sentences = 0
    affected_sources_pages: List[Dict] = []
    seen_affected: Set[Tuple[str, object]] = set()

    query_tokens = set(tokenize(query)) if not non_latin else set()

    # Build per-chunk clean sentence lists
    chunk_windows: List[Dict] = []
    all_clean_by_sid: Dict[str, Dict] = {}

    for chunk in retrieved_chunks:
        text = chunk.get("text", "") or ""
        src = str(chunk.get("source", "") or "")
        page = chunk.get("page")
        cid = chunk.get("chunk_id")
        section = chunk.get("section", "") or ""

        if is_garbled_chunk(text):
            key = (src, page)
            if key not in seen_affected:
                seen_affected.add(key)
                affected_sources_pages.append({"source": src, "page": page})

        raw_sents = split_sentences_smart(text)
        clean_sents: List[Dict] = []
        for s_idx, s_text in enumerate(raw_sents):
            if is_garbled_sentence(s_text):
                excluded_sentences += 1
                continue
            sid = f"c{cid}.s{s_idx}"
            entry = {
                "sid": sid,
                "chunk_id": cid,
                "sent_idx": s_idx,
                "source": src,
                "page": page,
                "section": section,
                "text": s_text,
                "substantive": not is_heading_or_short(s_text),
            }
            clean_sents.append(entry)
            all_clean_by_sid[sid] = entry

        if not clean_sents:
            continue

        # Select window for this chunk
        if non_latin:
            # Non-Latin queries: leading sentences of each chunk
            window = clean_sents[:4]
        else:
            # Latin-script queries: best sentence by lexical overlap +/- 1
            best_i = 0
            best_ov = -1.0
            for i, entry in enumerate(clean_sents):
                ov = _lexical_overlap_score(query_tokens, entry["text"])
                if ov > best_ov:
                    best_ov = ov
                    best_i = i
            lo = max(0, best_i - 1)
            hi = min(len(clean_sents), best_i + 2)
            window = clean_sents[lo:hi]

        chunk_windows.append({
            "source": src,
            "window": window,
            "all_clean": clean_sents,
        })

    # Pack windows within max_chars budget
    selected: List[Dict] = []
    selected_sids: Set[str] = set()
    used_chars = 0

    def _try_add(entry: Dict) -> bool:
        nonlocal used_chars
        if entry["sid"] in selected_sids:
            return False
        line_len = len(entry["sid"]) + len(entry["text"]) + 6
        if used_chars + line_len > max_chars and selected:
            return False
        selected.append(entry)
        selected_sids.add(entry["sid"])
        used_chars += line_len
        return True

    # Comparison queries: first guarantee at least one window per distinct document
    if wants_multi_doc:
        seen_docs: Set[str] = set()
        for cw in chunk_windows:
            if cw["source"] not in seen_docs:
                seen_docs.add(cw["source"])
                for entry in cw["window"]:
                    _try_add(entry)

    # Standard pass: add each chunk's selected window in retrieval rank order
    for cw in chunk_windows:
        for entry in cw["window"]:
            _try_add(entry)

    text_quality = {
        "excluded_sentences": excluded_sentences,
        "affected_sources_pages": affected_sources_pages,
    }
    return selected, all_clean_by_sid, text_quality
