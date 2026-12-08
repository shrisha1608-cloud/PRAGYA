"""
PRAGYA Evidence Validator (Multilingual, Relation-, Numerical-, and Negation-Aware).

Verifies whether retrieved evidence passages actually support a factual claim.
Never treats raw keyword overlap alone as proof of entailment.

Checks performed:
    1. Unicode-aware tokenization and normalization (English, Hindi, Tamil, Telugu).
    2. Numerical consistency verification (including Indic digits normalized to ASCII).
    3. Negation and polarity / antonym contradiction detection.
    4. Subject-object / directional relationship reversal detection (active & passive).
    5. Best supporting sentence/span extraction with lexical + char n-gram + optional
       embedding similarity.
    6. Optional LLM entailment verification (strictly requires a verbatim span check).
"""

from __future__ import annotations

import json
import re
import unicodedata
from typing import Dict, List, Optional, Set, Tuple

import numpy as np


# ============================================================
# CONFIGURATION
# ============================================================

MIN_SUPPORTING_WORDS = 2
HIGH_COVERAGE = 0.65
MEDIUM_COVERAGE = 0.35
HIGH_SIMILARITY = 0.50

# Unicode digit translation (Devanagari, Tamil, Telugu -> ASCII)
_INDIC_DIGITS = str.maketrans(
    "०१२३४५६७८९௦௧௨௩௪௫௬௭௮௯౦౧౨౩౪౫౬౭౮౯",
    "012345678901234567890123456789",
)

# ============================================================
# MULTILINGUAL STOPWORDS
# ============================================================

STOPWORDS: Set[str] = {
    # English
    "the", "a", "an", "and", "or", "but", "if", "then", "than", "that", "this",
    "these", "those", "is", "are", "was", "were", "be", "been", "being", "to",
    "of", "in", "on", "at", "for", "from", "with", "by", "as", "into", "through",
    "during", "about", "over", "after", "before", "between", "under", "above",
    "how", "why", "what", "which", "who", "where", "when", "do", "does", "did",
    "can", "could", "would", "should", "will", "may", "might", "their", "they",
    "them", "there", "here", "it", "its", "have", "has", "had", "very", "also",
    "such", "some", "many", "most", "other", "been", "being",
    # Hindi (Devanagari)
    "है", "हैं", "था", "थे", "थी", "का", "के", "की", "को", "में", "पर", "से",
    "और", "या", "यह", "वह", "इस", "उस", "एक", "भी", "कर", "करना", "किया",
    "होता", "होती", "होते", "गया", "गई", "गए", "लिए", "द्वारा", "कि", "जो",
    "तक", "साथ", "हो", "रहा", "रही", "रहे",
    # Tamil
    "மற்றும்", "என்று", "என்ற", "இது", "அது", "ஒரு", "உள்ள", "ஆகும்", "இல்",
    "உடன்", "மேலும்", "அல்லது", "என", "கொண்டு", "செய்ய", "வரும்", "போன்ற",
    # Telugu
    "మరియు", "అని", "ఇది", "అది", "ఒక", "ఉంది", "ఉన్నాయి", "కోసం", "ద్వారా",
    "లో", "పై", "నుండి", "వరకు", "కూడా", "లేదా", "అయిన", "చేసే",
}

# ============================================================
# NEGATION & POLARITY MARKERS (MULTILINGUAL)
# ============================================================

NEGATION_TOKENS: Set[str] = {
    # English
    "no", "not", "never", "none", "neither", "nor", "without", "cannot",
    "cant", "can't", "don't", "dont", "doesn't", "doesnt", "didn't", "didnt",
    "isn't", "isnt", "aren't", "arent", "wasn't", "wasnt", "weren't", "werent",
    "won't", "wont", "wouldn't", "wouldnt", "shouldn't", "shouldnt",
    "haven't", "havent", "hasn't", "hasnt", "hadn't", "hadnt",
    "lack", "lacks", "lacking", "lacked", "fail", "fails", "failed", "failing",
    "unable", "rarely", "hardly", "seldom", "absent", "denies", "denied",
    "false", "incorrect", "untrue", "disproved", "refuted", "impossible",
    # Hindi
    "नहीं", "न", "मत", "बिना", "अभाव", "असफल", "असंभव", "गलत",
    # Tamil
    "இல்லை", "அல்ல", "இன்றி", "தவிர", "முடியாது", "தவறு", "குறைவு",
    # Telugu
    "కాదు", "లేదు", "లేరు", "లేకుండా", "కాకుండా", "తప్పు", "సాధ్యంకాదు",
}

# Opposing polarity / antonym pairs (normalized tokens)
ANTONYM_PAIRS: List[Tuple[str, str]] = [
    ("increase", "decrease"),
    ("increased", "decreased"),
    ("increasing", "decreasing"),
    ("rise", "fall"),
    ("rose", "fell"),
    ("rising", "falling"),
    ("higher", "lower"),
    ("more", "less"),
    ("improve", "worsen"),
    ("improved", "worsened"),
    ("improving", "worsening"),
    ("regular", "irregular"),
    ("adequate", "inadequate"),
    ("sufficient", "insufficient"),
    ("available", "unavailable"),
    ("reliable", "unreliable"),
    ("allow", "ban"),
    ("allowed", "banned"),
    ("mandatory", "optional"),
    ("rural", "urban"),
    ("all", "none"),
    ("always", "never"),
    ("pass", "fail"),
    ("growth", "decline"),
    ("reduce", "increase"),
    ("reduced", "increased"),
    ("difficult", "easy"),
    ("challenging", "easy"),
    ("poor", "good"),
    ("shortage", "surplus"),
    # Hindi antonyms
    ("वृद्धि", "कमी"),
    ("बढ़", "घट"),
    ("ग्रामीण", "शहरी"),
    ("नियमित", "अनियमित"),
    ("उच्च", "निम्न"),
    # Tamil antonyms
    ("அதிகரிப்பு", "குறைவு"),
    ("கிராமப்புற", "நகர்ப்புற"),
    # Telugu antonyms
    ("పెరుగుదల", "తగ్గుదల"),
    ("గ్రామీణ", "పట్టణ"),
]

# English morphological normalization (conservative)
_EN_NORMALIZE: Dict[str, str] = {
    "students": "student",
    "schools": "school",
    "girls": "girl",
    "boys": "boy",
    "teachers": "teacher",
    "roads": "road",
    "buses": "bus",
    "routes": "route",
    "distances": "distance",
    "barriers": "barrier",
    "problems": "problem",
    "issues": "issue",
    "disabilities": "disability",
    "districts": "district",
    "villages": "village",
    "services": "service",
    "delays": "delay",
    "causes": "cause",
    "caused": "cause",
    "causing": "cause",
    "affects": "affect",
    "affected": "affect",
    "affecting": "affect",
    "reduces": "reduce",
    "reduced": "reduce",
    "reducing": "reduce",
    "increases": "increase",
    "increased": "increase",
    "increasing": "increase",
    "decreases": "decrease",
    "decreased": "decrease",
    "decreasing": "decrease",
    "improves": "improve",
    "improved": "improve",
    "improving": "improve",
    "prevents": "prevent",
    "prevented": "prevent",
    "preventing": "prevent",
    "educational": "education",
    "transportation": "transport",
    "attending": "attendance",
    "enrolment": "enrollment",
}

# ============================================================
# UNICODE-AWARE TOKENIZATION & NORMALIZATION
# ============================================================

# Matches words across Latin, Devanagari, Tamil, Telugu, and digits while
# keeping Indic combining vowel signs (matras / virama / anusvara) attached.
_TOKEN_RE = re.compile(
    r"[A-Za-z0-9]+(?:['’][A-Za-z]+)?"
    r"|[\u0900-\u097F]+"
    r"|[\u0B80-\u0BFF]+"
    r"|[\u0C00-\u0C7F]+",
    re.UNICODE,
)

_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?।॥])\s+|\n+")


def normalize_text(text: str) -> str:
    """Normalize Unicode (NFC) and convert Indic digits to ASCII."""
    if not text:
        return ""
    return unicodedata.normalize("NFC", str(text)).translate(_INDIC_DIGITS)


def raw_tokens(text: str) -> List[str]:
    """Return all Unicode-aware lowercase tokens (including negation & numbers)."""
    norm = normalize_text(text).lower()
    return _TOKEN_RE.findall(norm)


def normalize_word(word: str) -> str:
    """Conservative normalization preserving Indic scripts."""
    w = normalize_text(word).lower().strip()
    return _EN_NORMALIZE.get(w, w)


def tokenize(text: str) -> List[str]:
    """Extract normalized content words (Unicode-aware, stopwords removed)."""
    if not text:
        return []
    tokens = raw_tokens(text)
    result = []
    for tok in tokens:
        if tok in STOPWORDS:
            continue
        if len(tok) == 1 and not tok.isdigit():
            continue
        result.append(normalize_word(tok))
    return result


def split_sentences(text: str) -> List[str]:
    """Split text into sentences (Latin + Devanagari danda aware)."""
    norm = normalize_text(text).strip()
    if not norm:
        return []
    parts = [p.strip() for p in _SENTENCE_SPLIT_RE.split(norm) if p.strip()]
    return parts if parts else [norm]


def claim_keywords(claim: str) -> Set[str]:
    return set(tokenize(claim))


def evidence_keywords(evidence: str) -> Set[str]:
    return set(tokenize(evidence))


# ============================================================
# NUMERICAL VERIFICATION
# ============================================================

_NUMBER_RE = re.compile(
    r"(?<![A-Za-z0-9])(\d+(?:,\d{3})*(?:\.\d+)?)\s*(%|percent|per\s*cent|crore|lakh|million|billion|km|kilometers|kilometres|years?|months?|days?|hours?|rs\.?|inr|₹)?",
    re.IGNORECASE,
)


def extract_numbers(text: str) -> List[Tuple[float, str]]:
    """Extract normalized (numeric_value, unit) pairs from text."""
    norm = normalize_text(text)
    numbers: List[Tuple[float, str]] = []
    for match in _NUMBER_RE.finditer(norm):
        raw_num = match.group(1).replace(",", "")
        unit = (match.group(2) or "").strip().lower()
        if unit in {"percent", "per cent"}:
            unit = "%"
        elif unit in {"kilometers", "kilometres"}:
            unit = "km"
        elif unit in {"rs", "rs.", "₹"}:
            unit = "inr"
        try:
            numbers.append((float(raw_num), unit))
        except ValueError:
            continue
    return numbers


def _number_category(val: float, unit: str) -> str:
    if unit:
        return unit
    if 1900 <= val <= 2100 and float(val).is_integer():
        return "year"
    return "plain"


def check_numerical_consistency(claim: str, evidence: str) -> Dict:
    """
    Verify that every number asserted in the claim is supported by the evidence.
    Only treats numbers of compatible categories/units (e.g. % vs %, year vs year)
    as direct numerical contradictions.
    """
    claim_nums = extract_numbers(claim)
    if not claim_nums:
        return {
            "consistent": True,
            "contradicted": False,
            "claim_numbers": [],
            "evidence_numbers": [],
            "missing_numbers": [],
            "reason": None,
        }

    ev_nums = extract_numbers(evidence)
    missing: List[Tuple[float, str]] = []
    contradicted = False

    for c_val, c_unit in claim_nums:
        c_cat = _number_category(c_val, c_unit)
        matched = False
        for e_val, e_unit in ev_nums:
            if abs(c_val - e_val) <= 1e-6:
                if not c_unit or not e_unit or c_unit == e_unit:
                    matched = True
                    break
        if not matched:
            missing.append((c_val, c_unit))
            compatible_ev = [
                e_val for e_val, e_unit in ev_nums
                if _number_category(e_val, e_unit) == c_cat
            ]
            if compatible_ev:
                contradicted = True

    if not missing:
        return {
            "consistent": True,
            "contradicted": False,
            "claim_numbers": claim_nums,
            "evidence_numbers": ev_nums,
            "missing_numbers": [],
            "reason": None,
        }

    formatted_missing = ", ".join(f"{v:g}{u}" for v, u in missing)
    if contradicted:
        formatted_ev = ", ".join(f"{v:g}{u}" for v, u in ev_nums[:4])
        reason = (
            f"Numerical inconsistency: claim states {formatted_missing}, "
            f"which conflicts with evidence figures ({formatted_ev})."
        )
    else:
        reason = (
            f"Unverified numerical claim: {formatted_missing} does not appear in the evidence."
        )

    return {
        "consistent": False,
        "contradicted": contradicted,
        "claim_numbers": claim_nums,
        "evidence_numbers": ev_nums,
        "missing_numbers": missing,
        "reason": reason,
    }


# ============================================================
# NEGATION & POLARITY CONTRADICTION DETECTION
# ============================================================

def _count_negations(text: str) -> int:
    tokens = raw_tokens(text)
    count = 0
    for tok in tokens:
        if tok in NEGATION_TOKENS:
            count += 1
    # Multi-word Hindi / English negations
    norm = normalize_text(text).lower()
    if "not " in norm and "not only" in norm:
        count = max(0, count - 1)
    return count


def _has_antonym_conflict(claim_toks: Set[str], evidence_toks: Set[str]) -> Optional[Tuple[str, str]]:
    for a, b in ANTONYM_PAIRS:
        if (a in claim_toks and b in evidence_toks and a not in evidence_toks and b not in claim_toks):
            return (a, b)
        if (b in claim_toks and a in evidence_toks and b not in evidence_toks and a not in claim_toks):
            return (b, a)
    return None


def check_polarity_consistency(claim: str, evidence_sentence: str) -> Dict:
    """Detect negation flips and opposing antonym/polarity terms."""
    claim_neg = _count_negations(claim) % 2 == 1
    ev_neg = _count_negations(evidence_sentence) % 2 == 1

    claim_raw = set(raw_tokens(claim))
    ev_raw = set(raw_tokens(evidence_sentence))
    antonym = _has_antonym_conflict(claim_raw, ev_raw)

    # If both negation flipped AND antonym flipped, they may cancel (e.g., "not regular" vs "irregular").
    if claim_neg != ev_neg and antonym is not None:
        return {"consistent": True, "reason": None, "type": None}

    if claim_neg != ev_neg:
        return {
            "consistent": False,
            "type": "negation_mismatch",
            "reason": "Polarity contradiction: claim negation does not match the evidence statement.",
        }

    if antonym is not None:
        return {
            "consistent": False,
            "type": "antonym_mismatch",
            "reason": f"Polarity contradiction: claim uses '{antonym[0]}' whereas evidence states '{antonym[1]}'.",
        }

    return {"consistent": True, "reason": None, "type": None}


# ============================================================
# DIRECTIONAL / REVERSED RELATIONSHIP DETECTION
# ============================================================

_PASSIVE_PATTERNS = [
    re.compile(r"\b(?:is|are|was|were|been|be)\s+(caused|affected|reduced|increased|driven|triggered|funded|prevented|led|influenced|improved|worsened|replaced|managed|controlled)\s+by\b", re.IGNORECASE),
    re.compile(r"\b(?:due\s+to|because\s+of|caused\s+by|resulting\s+from)\b", re.IGNORECASE),
]

_ACTIVE_RELATION_PATTERNS = [
    re.compile(r"\b(causes?|caused|causing)\b", re.IGNORECASE),
    re.compile(r"\b(leads?\s+to|led\s+to|leading\s+to)\b", re.IGNORECASE),
    re.compile(r"\b(results?\s+in|resulted\s+in|resulting\s+in)\b", re.IGNORECASE),
    re.compile(r"\b(reduces?|reduced|reducing)\b", re.IGNORECASE),
    re.compile(r"\b(increases?|increased|increasing)\b", re.IGNORECASE),
    re.compile(r"\b(affects?|affected|affecting)\b", re.IGNORECASE),
    re.compile(r"\b(improves?|improved|improving)\b", re.IGNORECASE),
    re.compile(r"\b(prevents?|prevented|preventing)\b", re.IGNORECASE),
    re.compile(r"\b(exceeds?|exceeded|outperforms?|outperformed)\b", re.IGNORECASE),
    re.compile(r"\b(higher\s+than|lower\s+than|more\s+than|less\s+than|greater\s+than|fewer\s+than)\b", re.IGNORECASE),
    re.compile(r"\b(makes?|made|making)\b", re.IGNORECASE),
    re.compile(r"\b(drives?|drove|driving|triggers?|triggered)\b", re.IGNORECASE),
    re.compile(r"\b(funds?|funded|funding|replaces?|replaced|controls?|controlled|manages?|managed)\b", re.IGNORECASE),
]


def _extract_relation_sides(sentence: str) -> Optional[Tuple[Set[str], Set[str], str]]:
    """
    Extract canonical (agent/subject_tokens, patient/object_tokens, relation_kind).
    Passive voice ('X is caused by Y') is canonicalized to (Y, X) so it can be
    compared directly with active voice ('Y causes X').
    """
    norm = normalize_text(sentence)

    for pattern in _PASSIVE_PATTERNS:
        m = pattern.search(norm)
        if m:
            left = set(tokenize(norm[: m.start()]))
            right = set(tokenize(norm[m.end() :]))
            if left and right:
                # Passive: agent is on the right, patient is on the left
                return (right, left, "causal_passive")

    for pattern in _ACTIVE_RELATION_PATTERNS:
        m = pattern.search(norm)
        if m:
            left = set(tokenize(norm[: m.start()]))
            right = set(tokenize(norm[m.end() :]))
            if left and right:
                rel = m.group(1).lower()
                # Canonicalize "lower than" / "less than" / "fewer than" by flipping sides
                if any(k in rel for k in ("lower", "less", "fewer")):
                    return (right, left, "comparative")
                return (left, right, "active")

    return None


def check_relation_direction(claim: str, evidence_sentence: str) -> Dict:
    """Detect when a claim reverses subject/object or cause/effect relative to evidence."""
    c_rel = _extract_relation_sides(claim)
    e_rel = _extract_relation_sides(evidence_sentence)
    if not c_rel or not e_rel:
        return {"consistent": True, "reason": None}

    c_subj, c_obj, _ = c_rel
    e_subj, e_obj, _ = e_rel

    direct_score = len(c_subj & e_subj) + len(c_obj & e_obj)
    swapped_score = len(c_subj & e_obj) + len(c_obj & e_subj)

    # Reversal requires both sides to cross-match and exceed direct alignment.
    if (
        len(c_subj & e_obj) >= 1
        and len(c_obj & e_subj) >= 1
        and swapped_score > direct_score
    ):
        return {
            "consistent": False,
            "reason": "Reversed relationship: claim swaps subject/cause and object/effect compared to the evidence.",
        }

    return {"consistent": True, "reason": None}


# ============================================================
# SIMILARITY & SPAN SELECTION
# ============================================================

def _char_ngrams(text: str, n: int = 3) -> Set[str]:
    cleaned = re.sub(r"\s+", " ", normalize_text(text).lower()).strip()
    if len(cleaned) < n:
        return {cleaned} if cleaned else set()
    return {cleaned[i : i + n] for i in range(len(cleaned) - n + 1)}


def char_ngram_similarity(a: str, b: str, n: int = 3) -> float:
    """Language-agnostic character n-gram Jaccard similarity (works on Indic scripts)."""
    ga = _char_ngrams(a, n)
    gb = _char_ngrams(b, n)
    if not ga or not gb:
        return 0.0
    return len(ga & gb) / len(ga | gb)


def calculate_overlap(claim: str, evidence: str) -> Dict:
    claim_words = claim_keywords(claim)
    evidence_words = evidence_keywords(evidence)
    if not claim_words:
        return {"overlap": 0.0, "matched_words": [], "claim_words": []}
    matched = claim_words & evidence_words
    return {
        "overlap": len(matched) / len(claim_words),
        "matched_words": sorted(matched),
        "claim_words": sorted(claim_words),
    }


def phrase_match(claim: str, evidence: str) -> bool:
    claim_text = " ".join(tokenize(claim))
    evidence_text = " ".join(tokenize(evidence))
    if not claim_text:
        return False
    return claim_text in evidence_text


def _select_best_sentence(claim: str, evidence: str) -> Tuple[str, float, float]:
    """Return (best_sentence, token_overlap, ngram_similarity)."""
    sentences = split_sentences(evidence)
    if not sentences:
        return "", 0.0, 0.0

    best_sent = sentences[0]
    best_score = -1.0
    best_overlap = 0.0
    best_ngram = 0.0

    for sent in sentences:
        ov = calculate_overlap(claim, sent)["overlap"]
        ng = char_ngram_similarity(claim, sent)
        combined = 0.65 * ov + 0.35 * ng
        if combined > best_score:
            best_score = combined
            best_sent = sent
            best_overlap = ov
            best_ngram = ng

    return best_sent, best_overlap, best_ngram


def _cosine_similarity(vec_a: Optional[np.ndarray], vec_b: Optional[np.ndarray]) -> Optional[float]:
    if vec_a is None or vec_b is None:
        return None
    a = np.asarray(vec_a, dtype="float32")
    b = np.asarray(vec_b, dtype="float32")
    na = float(np.linalg.norm(a))
    nb = float(np.linalg.norm(b))
    if na == 0.0 or nb == 0.0:
        return None
    return float(np.dot(a, b) / (na * nb))


# ============================================================
# OPTIONAL LLM ENTAILMENT CHECK (SPAN-VERIFIED)
# ============================================================

def _llm_entailment_check(claim: str, evidence: str) -> Optional[Dict]:
    """
    Optional LLM entailment check. Only trusted if the LLM provides a verbatim
    supporting_span that actually exists in the evidence text.
    """
    try:
        from llm.qwen import generate_response
    except Exception:
        return None

    prompt = (
        "Check if the EVIDENCE entails, partially supports, or contradicts/does not support the CLAIM.\n"
        'Return JSON: {"verdict":"SUPPORTED|PARTIALLY_SUPPORTED|UNSUPPORTED",'
        '"supporting_span":"exact verbatim quote from evidence or empty string",'
        '"reason":"short reason"}\n\n'
        f"CLAIM:\n{claim}\n\nEVIDENCE:\n{evidence}"
    )
    try:
        raw = generate_response(prompt)
        parsed = json.loads(raw)
        if not isinstance(parsed, dict):
            return None
        verdict = str(parsed.get("verdict", "")).upper().strip()
        span = str(parsed.get("supporting_span", "")).strip()
        if verdict not in {"SUPPORTED", "PARTIALLY_SUPPORTED", "UNSUPPORTED"}:
            return None
        # Require verbatim span verification for any positive entailment verdict.
        if verdict in {"SUPPORTED", "PARTIALLY_SUPPORTED"}:
            if not span or normalize_text(span).lower() not in normalize_text(evidence).lower():
                return None
        return {
            "verdict": verdict,
            "supporting_span": span,
            "reason": str(parsed.get("reason", "")).strip(),
        }
    except Exception:
        return None


# ============================================================
# VALIDATE SINGLE EVIDENCE PASSAGE
# ============================================================

def validate_evidence(
    claim: str,
    evidence: str,
    *,
    claim_embedding: Optional[np.ndarray] = None,
    evidence_embedding: Optional[np.ndarray] = None,
    use_llm_entailment: bool = False,
) -> Dict:
    """Validate one evidence passage against one factual claim."""
    if not claim or not claim.strip():
        return {
            "status": "UNSUPPORTED",
            "strength": "NONE",
            "overlap": 0.0,
            "similarity": 0.0,
            "matched_words": [],
            "supporting_span": "",
            "contradictions": [],
            "reason": "Claim is empty.",
        }

    if not evidence or not evidence.strip():
        return {
            "status": "UNSUPPORTED",
            "strength": "NONE",
            "overlap": 0.0,
            "similarity": 0.0,
            "matched_words": [],
            "supporting_span": "",
            "contradictions": [],
            "reason": "Evidence is empty.",
        }

    full_overlap = calculate_overlap(claim, evidence)
    matched_words = full_overlap["matched_words"]
    best_sentence, sent_overlap, ngram_sim = _select_best_sentence(claim, evidence)

    # Effective concept coverage uses the better of sentence-level and chunk-level overlap,
    # while contradiction checks focus on the best matching sentence (with chunk fallback for numbers).
    coverage = max(full_overlap["overlap"], sent_overlap)
    emb_sim = _cosine_similarity(claim_embedding, evidence_embedding)
    similarity = emb_sim if emb_sim is not None else ngram_sim

    contradictions: List[str] = []

    # 1. Numerical verification (highest precision check)
    num_check = check_numerical_consistency(claim, evidence)
    if not num_check["consistent"]:
        if num_check["contradicted"]:
            contradictions.append("numerical_mismatch")
            return {
                "status": "CONTRADICTED",
                "strength": "NONE",
                "overlap": round(coverage, 4),
                "similarity": round(similarity, 4),
                "matched_words": matched_words,
                "supporting_span": best_sentence,
                "contradictions": contradictions,
                "reason": num_check["reason"],
            }
        # Missing number without an explicit conflicting figure: cannot be SUPPORTED.
        contradictions.append("unverified_number")

    # 2. Negation & polarity verification
    polarity = check_polarity_consistency(claim, best_sentence or evidence)
    if not polarity["consistent"]:
        contradictions.append(polarity["type"] or "polarity_mismatch")
        return {
            "status": "CONTRADICTED",
            "strength": "NONE",
            "overlap": round(coverage, 4),
            "similarity": round(similarity, 4),
            "matched_words": matched_words,
            "supporting_span": best_sentence,
            "contradictions": contradictions,
            "reason": polarity["reason"],
        }

    # 3. Reversed relationship (subject-object / cause-effect swap)
    relation = check_relation_direction(claim, best_sentence or evidence)
    if not relation["consistent"]:
        contradictions.append("reversed_relation")
        return {
            "status": "CONTRADICTED",
            "strength": "NONE",
            "overlap": round(coverage, 4),
            "similarity": round(similarity, 4),
            "matched_words": matched_words,
            "supporting_span": best_sentence,
            "contradictions": contradictions,
            "reason": relation["reason"],
        }

    # 4. If claim had an unverified number (not contradicted, just absent), cap at PARTIALLY_SUPPORTED or UNSUPPORTED
    if "unverified_number" in contradictions:
        if coverage >= MEDIUM_COVERAGE and len(matched_words) >= MIN_SUPPORTING_WORDS:
            return {
                "status": "PARTIALLY_SUPPORTED",
                "strength": "LOW",
                "overlap": round(coverage, 4),
                "similarity": round(similarity, 4),
                "matched_words": matched_words,
                "supporting_span": best_sentence,
                "contradictions": contradictions,
                "reason": num_check["reason"],
            }
        return {
            "status": "UNSUPPORTED",
            "strength": "NONE",
            "overlap": round(coverage, 4),
            "similarity": round(similarity, 4),
            "matched_words": matched_words,
            "supporting_span": "",
            "contradictions": contradictions,
            "reason": num_check["reason"],
        }

    # 5. Optional span-verified LLM entailment check
    if use_llm_entailment and coverage >= MEDIUM_COVERAGE:
        llm_res = _llm_entailment_check(claim, evidence)
        if llm_res:
            strength = "HIGH" if llm_res["verdict"] == "SUPPORTED" else ("MEDIUM" if llm_res["verdict"] == "PARTIALLY_SUPPORTED" else "NONE")
            return {
                "status": llm_res["verdict"],
                "strength": strength,
                "overlap": round(coverage, 4),
                "similarity": round(similarity, 4),
                "matched_words": matched_words,
                "supporting_span": llm_res["supporting_span"] or best_sentence,
                "contradictions": contradictions,
                "reason": llm_res["reason"] or "Verified via span-grounded entailment.",
            }

    # 6. Direct phrase / high-alignment support (never HIGH purely from raw overlap)
    direct = phrase_match(claim, evidence)
    if direct and len(matched_words) >= MIN_SUPPORTING_WORDS:
        return {
            "status": "SUPPORTED",
            "strength": "HIGH",
            "overlap": round(coverage, 4),
            "similarity": round(max(similarity, 0.85), 4),
            "matched_words": matched_words,
            "supporting_span": best_sentence,
            "contradictions": [],
            "reason": "The claim is directly supported by a verified passage in the evidence.",
        }

    # Strong alignment requires BOTH high concept coverage AND sentence-level alignment/similarity
    if (
        coverage >= HIGH_COVERAGE
        and len(matched_words) >= MIN_SUPPORTING_WORDS
        and (sent_overlap >= 0.55 or similarity >= HIGH_SIMILARITY)
    ):
        # Assign HIGH only when both sentence overlap and similarity are strong; otherwise MEDIUM.
        strength = "HIGH" if (sent_overlap >= 0.70 and similarity >= 0.45) else "MEDIUM"
        return {
            "status": "SUPPORTED",
            "strength": strength,
            "overlap": round(coverage, 4),
            "similarity": round(similarity, 4),
            "matched_words": matched_words,
            "supporting_span": best_sentence,
            "contradictions": [],
            "reason": "Evidence supports the claim's key concepts, figures, and polarity.",
        }

    if (
        coverage >= MEDIUM_COVERAGE
        and len(matched_words) >= MIN_SUPPORTING_WORDS
    ) or (emb_sim is not None and emb_sim >= 0.60 and len(matched_words) >= 1):
        return {
            "status": "PARTIALLY_SUPPORTED",
            "strength": "MEDIUM" if coverage >= 0.50 else "LOW",
            "overlap": round(coverage, 4),
            "similarity": round(similarity, 4),
            "matched_words": matched_words,
            "supporting_span": best_sentence,
            "contradictions": [],
            "reason": "Evidence shares relevant concepts with the claim but does not establish full support.",
        }

    return {
        "status": "UNSUPPORTED",
        "strength": "NONE",
        "overlap": round(coverage, 4),
        "similarity": round(similarity, 4),
        "matched_words": matched_words,
        "supporting_span": "",
        "contradictions": [],
        "reason": "Retrieved evidence does not establish the claim.",
    }


# ============================================================
# VALIDATE MULTIPLE EVIDENCE ITEMS
# ============================================================

def validate_claim(
    claim: str,
    evidence_items: List[Dict],
    *,
    use_llm_entailment: bool = False,
) -> Dict:
    """Validate a claim against multiple retrieved evidence chunks."""
    if not evidence_items:
        return {
            "claim": claim,
            "status": "UNSUPPORTED",
            "strength": "NONE",
            "evidence_count": 0,
            "supporting_evidence": [],
            "partial_evidence": [],
            "contradicting_evidence": [],
            "all_results": [],
            "reason": "No relevant evidence was retrieved to evaluate this claim.",
        }

    results = []
    for item in evidence_items:
        evidence_text = item.get("text", "")
        validation = validate_evidence(
            claim,
            evidence_text,
            use_llm_entailment=use_llm_entailment,
        )
        results.append({
            "chunk_id": item.get("chunk_id"),
            "source": item.get("source", ""),
            "page": item.get("page"),
            "section": item.get("section", ""),
            "text": evidence_text,
            "supporting_span": validation.get("supporting_span", ""),
            "validation": validation,
        })

    supported = [r for r in results if r["validation"]["status"] == "SUPPORTED"]
    partial = [r for r in results if r["validation"]["status"] == "PARTIALLY_SUPPORTED"]
    contradicted = [
        r for r in results
        if r["validation"].get("contradictions")
        and any(c != "unverified_number" for c in r["validation"]["contradictions"])
    ]

    # If a high-overlap passage directly contradicts the claim and nothing strongly supports it,
    # surface the contradiction clearly.
    if supported and not contradicted:
        best_strength = (
            "HIGH"
            if any(r["validation"]["strength"] == "HIGH" for r in supported)
            else "MEDIUM"
        )
        final_status = "SUPPORTED"
        final_strength = best_strength
        reason = supported[0]["validation"]["reason"]
    elif supported and contradicted:
        # Conflicting evidence across chunks -> downgrade to PARTIALLY_SUPPORTED
        final_status = "PARTIALLY_SUPPORTED"
        final_strength = "LOW"
        reason = (
            "Conflicting evidence found: at least one passage supports the claim, "
            f"while another contradicts it ({contradicted[0]['validation']['reason']})."
        )
    elif contradicted:
        final_status = "CONTRADICTED"
        final_strength = "NONE"
        reason = contradicted[0]["validation"]["reason"]
    elif partial:
        final_status = "PARTIALLY_SUPPORTED"
        final_strength = (
            "MEDIUM"
            if any(r["validation"]["strength"] == "MEDIUM" for r in partial)
            else "LOW"
        )
        reason = partial[0]["validation"]["reason"]
    else:
        final_status = "UNSUPPORTED"
        final_strength = "NONE"
        reason = "Retrieved evidence does not support the claim."

    return {
        "claim": claim,
        "status": final_status,
        "strength": final_strength,
        "evidence_count": len(evidence_items),
        "supporting_evidence": supported,
        "partial_evidence": partial,
        "contradicting_evidence": contradicted,
        "all_results": results,
        "reason": reason,
    }
