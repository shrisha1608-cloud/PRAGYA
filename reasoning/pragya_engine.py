"""
PRAGYA Claim-First, Sentence-Cited, Latency-Bounded Policy Intelligence Engine (Stage 3).

Pipeline:
    1. Retrieve evidence with relevance thresholds (rag.pdf_retriever).
    2. Apply serving-time text-quality guard (3A) & sentence packaging <= 2,400 chars (3B).
    3. Pass 1 (3C): Prompt local Qwen for at most 3 English claims citing exact sentence IDs
       (c<chunk_id>.s<n>), num_predict=300, num_ctx=2048, temperature=0, think=False.
    4. Verify every sid server-side; set quote verbatim from the sentence text; validate each
       claim strictly against its own cited sentence(s).
    5. Compose answer_text server-side ONLY from SUPPORTED and PARTIALLY_SUPPORTED claims;
       withhold CONTRADICTED/UNSUPPORTED claims; abstain cleanly if 0 survive; degrade to
       GENERATION_UNAVAILABLE on Pass 1 LLM failure/timeout.
    6. Cache verified answers by answer_id (TTL 15 min, max 200 entries) for Pass 2
       POST /translate-claims with numeric-multiset and Latin-acronym integrity checks (3E).
"""

from __future__ import annotations

import copy
import hashlib
import json
import logging
import re
import secrets
import threading
import time
from collections import Counter, OrderedDict
from typing import Dict, List, Optional, Tuple

from backend.config import (
    ANSWER_CACHE_MAX_ENTRIES as _CFG_ANSWER_CACHE_MAX_ENTRIES,
    ASK_TOP_K,
    EMBEDDING_MODEL,
    ENABLE_LLM_ENTAILMENT,
    ENABLE_QUERY_REWRITE,
    LLM_JSON_RETRIES,
    MIN_HYBRID_SCORE,
    MIN_SEMANTIC_SCORE,
    QWEN_MODEL,
    TRANSLATE_TIMEOUT_SECONDS,
)
from backend.document_registry import get_document_meta, is_demo_document, should_include_demo_docs
from llm.qwen import UpstreamLLMError, generate_response
from rag.evidence_validator import (
    _PARTIAL_QUANTIFIERS,
    _UNIVERSAL_QUANTIFIERS,
    _count_negations_detailed,
    extract_numbers,
    normalize_text,
    raw_tokens,
    validate_claim as validate_claim_against_evidence,
)
from rag.language_utils import detect_language, is_cross_document_query
from rag.pdf_retriever import search_with_diagnostics
from rag.pdf_vector_store import get_index_health
from rag.text_quality import package_sentences

logger = logging.getLogger("pragya.engine")

MAX_PASS1_CLAIMS = 3
PASS1_EVIDENCE_MAX_CHARS = 2400
PASS1_NUM_PREDICT = 300
PASS1_NUM_CTX = 2048
PASS2_NUM_PREDICT = 400
PASS2_NUM_CTX = 2048

ANSWER_CACHE_TTL_SECONDS = 900  # 15 minutes
ANSWER_CACHE_MAX_ENTRIES = 200

_LANGUAGE_NAMES = {
    "en": "English",
    "hi": "Hindi (Devanagari script)",
    "ta": "Tamil",
    "te": "Telugu",
}

_ACRONYM_RE = re.compile(r"\b[A-Z]{2,}\b")

# Thread-safe in-memory TTL cache for verified answers (keyed by answer_id)
_CACHE_LOCK = threading.Lock()
_ANSWER_CACHE: "OrderedDict[str, Dict]" = OrderedDict()

# Generation-aware LRU answer cache keyed by (normalized_question, lang, index_generation, config_hash)
_QUERY_ANSWER_LOCK = threading.Lock()
_QUERY_ANSWER_CACHE: "OrderedDict[tuple, Dict]" = OrderedDict()
QUERY_ANSWER_CACHE_MAX = _CFG_ANSWER_CACHE_MAX_ENTRIES


def clear_answer_cache() -> None:
    """Clear both verified-claim translation cache and generation-aware answer cache."""
    with _CACHE_LOCK:
        _ANSWER_CACHE.clear()
    with _QUERY_ANSWER_LOCK:
        _QUERY_ANSWER_CACHE.clear()


def _answer_cache_key(cleaned_query: str, response_lang: str) -> tuple:
    norm_q = " ".join(cleaned_query.lower().split())
    try:
        gen = int((get_index_health() or {}).get("generation") or 0)
    except Exception:
        gen = 0
    cfg_raw = (
        f"{QWEN_MODEL}|{EMBEDDING_MODEL}|{MIN_SEMANTIC_SCORE}|{MIN_HYBRID_SCORE}|"
        f"{ASK_TOP_K}|{ENABLE_QUERY_REWRITE}|{should_include_demo_docs()}"
    )
    cfg_hash = hashlib.sha256(cfg_raw.encode("utf-8")).hexdigest()[:16]
    return (norm_q, response_lang, gen, cfg_hash)


# =============================================================
# ANSWER CACHE (3E)
# =============================================================

def _prune_cache_locked(now: float) -> None:
    expired = [k for k, v in _ANSWER_CACHE.items() if now - v["created_at"] > ANSWER_CACHE_TTL_SECONDS]
    for k in expired:
        _ANSWER_CACHE.pop(k, None)
    while len(_ANSWER_CACHE) > ANSWER_CACHE_MAX_ENTRIES:
        _ANSWER_CACHE.popitem(last=False)


def _store_verified_answer(
    answer_id: str,
    displayed_claims: List[Dict],
    owner_id: Optional[str] = None,
) -> None:
    now = time.monotonic()
    with _CACHE_LOCK:
        _prune_cache_locked(now)
        _ANSWER_CACHE[answer_id] = {
            "created_at": now,
            "owner_id": owner_id,
            "displayed_claims": [
                {
                    "sid": c["sid"],
                    "claim": c["claim"],
                    "status": c["status"],
                    "label": c.get("label", ""),
                    "source": c.get("source", ""),
                    "page": c.get("page"),
                    "quote": c.get("quote", ""),
                }
                for c in displayed_claims
            ],
        }
        _ANSWER_CACHE.move_to_end(answer_id)


def get_cached_answer(answer_id: str) -> Optional[Dict]:
    now = time.monotonic()
    with _CACHE_LOCK:
        _prune_cache_locked(now)
        entry = _ANSWER_CACHE.get(answer_id)
        if entry is None:
            return None
        _ANSWER_CACHE.move_to_end(answer_id)
        return entry


# =============================================================
# SAFE JSON PARSER
# =============================================================

def parse_qwen_json(raw_response: str) -> dict:
    """
    Convert Qwen's response into a Python dictionary.

    Handles empty responses, <think> blocks, markdown fences, and trailing text.
    """
    if not raw_response:
        raise ValueError("Qwen returned an empty response")

    text = str(raw_response).strip()
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.IGNORECASE | re.DOTALL)
    text = re.sub(r"^```json\s*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"^```\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    text = text.strip()

    try:
        parsed = json.loads(text)
        if not isinstance(parsed, dict):
            raise ValueError("Qwen response is not a JSON object")
        return parsed
    except json.JSONDecodeError:
        pass

    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1 or end <= start:
        raise ValueError("No JSON object found in Qwen response")

    json_text = text[start : end + 1]
    try:
        parsed = json.loads(json_text)
        if not isinstance(parsed, dict):
            raise ValueError("Extracted response is not a JSON object")
        return parsed
    except json.JSONDecodeError as exc:
        raise ValueError(f"Malformed JSON from Qwen: {exc}") from exc


# =============================================================
# SENTENCE-CITED VERIFICATION (3C)
# =============================================================

def _parse_claim_sids(item: Dict) -> List[str]:
    """Extract 1 or 2 sentence IDs from a claim dict ('sid' string or 'sids' list)."""
    raw_sids = item.get("sids")
    if isinstance(raw_sids, list):
        return [str(s).strip() for s in raw_sids if str(s).strip()][:2]
    raw_sid = str(item.get("sid", "") or "").strip()
    if not raw_sid:
        return []
    return [s.strip() for s in re.split(r"[,;\s]+", raw_sid) if s.strip()][:2]


def _resolve_cited_sentences(
    sids: List[str],
    packaged_by_sid: Dict[str, Dict],
) -> Optional[List[Dict]]:
    """
    Resolve 1 sid, or 2 consecutive sids in the same chunk.
    Returns None if any sid is unknown or if 2 sids are non-consecutive.
    """
    if not sids:
        return None
    first = packaged_by_sid.get(sids[0])
    if first is None:
        return None
    if len(sids) == 1:
        return [first]
    second = packaged_by_sid.get(sids[1])
    if second is None:
        return None
    if (
        second["chunk_id"] == first["chunk_id"]
        and second["source"] == first["source"]
        and abs(int(second["sent_idx"]) - int(first["sent_idx"])) == 1
    ):
        pair = sorted([first, second], key=lambda x: int(x["sent_idx"]))
        return pair
    # Non-consecutive second sid -> reject
    return None


def _build_unverified_context_items(selected_sentences: List[Dict]) -> List[Dict]:
    """Label retrieved context explicitly as NOT cited by the model and NOT verified."""
    items = []
    for s in selected_sentences:
        reg = get_document_meta(s["source"])
        items.append({
            "sid": s["sid"],
            "source": s["source"],
            "title": reg["title"],
            "doc_type": reg["doc_type"],
            "page": s["page"],
            "section": s.get("section", ""),
            "chunk_id": s["chunk_id"],
            "quote": s["text"],
            "finding": s["text"],
            "text": s["text"],
            "verified": False,
            "label": "retrieved context, not cited by the model",
        })
    return items


def _build_cross_document_analysis(
    evidence_items: List[Dict],
    all_claims: List[Dict],
) -> Tuple[List[Dict], Dict]:
    grouped: Dict[str, List[Dict]] = {}
    for item in evidence_items:
        src = str(item.get("source") or "Unknown source")
        grouped.setdefault(src, []).append(item)

    evidence_by_document: List[Dict] = []
    for src, items in grouped.items():
        pages = sorted({int(i["page"]) for i in items if isinstance(i.get("page"), int)})
        evidence_by_document.append({
            "source": src,
            "pages": pages,
            "chunk_count": len(items),
            "items": items,
        })

    conflicting_claims = [c["claim"] for c in all_claims if c.get("status") == "CONTRADICTED"]
    analysis = {
        "multi_document": len(evidence_by_document) > 1,
        "document_count": len(evidence_by_document),
        "documents_compared": [g["source"] for g in evidence_by_document],
        "has_conflicts": len(conflicting_claims) > 0,
        "conflicting_claims": conflicting_claims,
    }
    return evidence_by_document, analysis


def _empty_legacy_fields() -> Dict[str, str]:
    """3D: Keep legacy narrative fields present and empty for frontend compatibility."""
    return {
        "potential_issue": "",
        "connection": "",
        "historical_signal": "",
        "potential_policy_gap": "",
        "what_to_investigate_next": "",
    }


def _abstention_response(
    retrieval_status: str,
    diag: Dict,
    *,
    detected_language: str = "en",
    is_code_mixed: bool = False,
    response_language: str = "en",
) -> Dict:
    return {
        "answer_id": None,
        "abstained": True,
        "retrieval_status": retrieval_status,
        "detected_language": detected_language,
        "response_language": response_language,
        "is_code_mixed": is_code_mixed,
        "answer_text": "",
        "displayed_claims": [],
        "withheld_claims": [],
        "claims": [],
        "evidence": [],
        "evidence_by_document": [],
        "cross_document_analysis": {
            "multi_document": False,
            "document_count": 0,
            "documents_compared": [],
            "has_conflicts": False,
            "conflicting_claims": [],
        },
        "overall_status": retrieval_status,
        "confidence": "LOW",
        "retrieved_sources": [],
        "text_quality": {"excluded_sentences": 0, "affected_sources_pages": []},
        "verification_summary": {
            "claims_total": 0,
            "supported": 0,
            "partial": 0,
            "withheld": 0,
            "citations_rejected": 0,
            "excluded_garbled_sentences": 0,
        },
        "verification": {
            "rejected_citations": 0,
            "max_semantic_score": diag.get("max_semantic_score"),
            "filtered_out_count": diag.get("filtered_out_count", 0),
        },
        **_empty_legacy_fields(),
    }


# =============================================================
# PASS 1: CLAIM-FIRST ANALYSIS (3A-3D, 3F)
# =============================================================

def analyze(query: str, language: str = "en", *, user_id: Optional[str] = None) -> Dict:
    """Run claim-first, sentence-cited, latency-bounded analysis."""
    cleaned_query = (query or "").strip()
    if not cleaned_query:
        return {"error": "Query cannot be empty.", "retrieved_sources": []}

    lang_info = detect_language(cleaned_query)
    detected_lang = lang_info.get("language", "en")
    is_code_mixed = bool(lang_info.get("is_code_mixed", False))
    non_latin = float(lang_info.get("non_latin_ratio", 0.0)) >= 0.25
    wants_multi_doc = is_cross_document_query(cleaned_query)

    requested_lang = (language or "en").strip().lower()
    if requested_lang in {"hi", "ta", "te"}:
        response_lang = requested_lang
    elif requested_lang == "auto" or detected_lang in {"hi", "ta", "te"}:
        response_lang = detected_lang
    else:
        response_lang = "en"

    # Stage 8: Generation-aware LRU answer cache lookup (preserves full verification data)
    cache_key = _answer_cache_key(cleaned_query, response_lang)
    if QUERY_ANSWER_CACHE_MAX > 0:
        with _QUERY_ANSWER_LOCK:
            cached_payload = _QUERY_ANSWER_CACHE.get(cache_key)
            if cached_payload is not None:
                _QUERY_ANSWER_CACHE.move_to_end(cache_key)
                hit = copy.deepcopy(cached_payload)
                hit["cached"] = True
                if hit.get("displayed_claims"):
                    fresh_aid = secrets.token_urlsafe(24)
                    _store_verified_answer(fresh_aid, hit["displayed_claims"], owner_id=user_id)
                    hit["answer_id"] = fresh_aid
                return hit

    # 1. Retrieve evidence with relevance thresholds
    diag = search_with_diagnostics(
        cleaned_query,
        top_k=ASK_TOP_K,
        enable_rewrite=ENABLE_QUERY_REWRITE,
    )
    retrieval_status = diag["status"]
    results = diag["results"]

    if retrieval_status in {"NO_INDEX", "NO_DOCUMENTS", "NO_RELEVANT_EVIDENCE"} or not results:
        return _abstention_response(
            retrieval_status,
            diag,
            detected_language=detected_lang,
            is_code_mixed=is_code_mixed,
            response_language=response_lang,
        )

    # Stage 5: Filter demo chunks after retrieval, before sentence packaging when disabled
    if not should_include_demo_docs():
        results = [r for r in results if not is_demo_document(r.get("source", ""))]
        if not results:
            return _abstention_response(
                "NO_RELEVANT_EVIDENCE",
                diag,
                detected_language=detected_lang,
                is_code_mixed=is_code_mixed,
                response_language=response_lang,
            )

    retrieved_sources = [
        {
            "source": item.get("source"),
            "page": item.get("page"),
            "section": item.get("section", ""),
            "chunk_id": item.get("chunk_id"),
            "semantic_score": item.get("semantic_score"),
            "hybrid_score": item.get("hybrid_score"),
            "distance": item.get("distance"),
        }
        for item in results
    ]

    # 2. Serving-time text quality guard (3A) & sentence packaging (3B)
    selected_sentences, _, text_quality = package_sentences(
        results,
        cleaned_query,
        max_chars=PASS1_EVIDENCE_MAX_CHARS,
        non_latin=non_latin,
        wants_multi_doc=wants_multi_doc,
    )
    packaged_by_sid = {s["sid"]: s for s in selected_sentences}

    # Stage 11: Abstain cleanly if retrieved sentences are heading-only / too short (no substantive prose)
    has_substantive = any(s.get("substantive", True) for s in selected_sentences)
    if selected_sentences and not has_substantive:
        text_quality = {**text_quality, "non_substantive_only": True}
        context_items = _build_unverified_context_items(selected_sentences)
        ev_by_doc, cross_doc = _build_cross_document_analysis(context_items, [])
        return {
            "answer_id": None,
            "cached": False,
            "abstained": True,
            "retrieval_status": "OK",
            "detected_language": detected_lang,
            "response_language": response_lang,
            "is_code_mixed": is_code_mixed,
            "answer_text": "",
            "displayed_claims": [],
            "withheld_claims": [],
            "claims": [],
            "evidence": context_items,
            "evidence_by_document": ev_by_doc,
            "cross_document_analysis": cross_doc,
            "overall_status": "ABSTAINED_NO_VERIFIED_CLAIMS",
            "confidence": "LOW",
            "retrieved_sources": retrieved_sources,
            "text_quality": text_quality,
            "verification_summary": {
                "claims_total": 0,
                "supported": 0,
                "partial": 0,
                "withheld": 0,
                "citations_rejected": 0,
                "excluded_garbled_sentences": text_quality["excluded_sentences"],
            },
            "verification": {
                "rejected_citations": 0,
                "max_semantic_score": diag.get("max_semantic_score"),
                "filtered_out_count": diag.get("filtered_out_count", 0),
            },
            **_empty_legacy_fields(),
        }

    if not selected_sentences:
        return {
            "answer_id": None,
            "abstained": True,
            "retrieval_status": "OK",
            "detected_language": detected_lang,
            "response_language": response_lang,
            "is_code_mixed": is_code_mixed,
            "answer_text": "",
            "displayed_claims": [],
            "withheld_claims": [],
            "claims": [],
            "evidence": [],
            "evidence_by_document": [],
            "cross_document_analysis": {
                "multi_document": False,
                "document_count": 0,
                "documents_compared": [],
                "has_conflicts": False,
                "conflicting_claims": [],
            },
            "overall_status": "ABSTAINED_NO_VERIFIED_CLAIMS",
            "confidence": "LOW",
            "retrieved_sources": retrieved_sources,
            "text_quality": text_quality,
            "verification_summary": {
                "claims_total": 0,
                "supported": 0,
                "partial": 0,
                "withheld": 0,
                "citations_rejected": 0,
                "excluded_garbled_sentences": text_quality["excluded_sentences"],
            },
            "verification": {
                "rejected_citations": 0,
                "max_semantic_score": diag.get("max_semantic_score"),
                "filtered_out_count": diag.get("filtered_out_count", 0),
            },
            **_empty_legacy_fields(),
        }

    # 3. Pass 1 compact prompt (opaque sequential labels [S1], [S2]... prevent off-by-one sid errors)
    label_to_sent: Dict[str, Dict] = {}
    prompt_lines: List[str] = []
    for idx_s, s in enumerate(selected_sentences, start=1):
        lbl = f"S{idx_s}"
        label_to_sent[lbl] = s
        prompt_lines.append(f"[{lbl}] {s['text']}")
    sent_block = "\n".join(prompt_lines)
    lookup_by_sid: Dict[str, Dict] = {**packaged_by_sid, **label_to_sent}

    prompt = (
        "Answer the query using ONLY the numbered sentences below.\n"
        'Return JSON: {"claims":[{"sid":"S1","claim":"..."}]}\n'
        "Rules:\n"
        "- Up to 3 concise factual claims in English.\n"
        '- Each claim must cite one exact label from SENTENCES (e.g. "S1") or two consecutive labels from the same passage (e.g. "S1,S2").\n'
        "- Use ONLY facts stated in the cited sentence. Do not invent numbers, dates, or outside facts.\n"
        "- Return ONLY valid JSON. No markdown, no <think>.\n\n"
        f"QUERY:\n{cleaned_query}\n\n"
        f"SENTENCES:\n{sent_block}"
    )

    parsed: Optional[Dict] = None
    last_error: Optional[Exception] = None
    max_attempts = 1 + max(0, LLM_JSON_RETRIES)

    for attempt in range(1, max_attempts + 1):
        try:
            raw_response = generate_response(
                prompt,
                format_json=True,
                num_predict=PASS1_NUM_PREDICT,
                num_ctx=PASS1_NUM_CTX,
            )
        except (UpstreamLLMError, Exception) as exc:
            last_error = exc
            logger.warning("Pass 1 LLM generation failed on attempt %d: %s", attempt, exc)
            parsed = None
            break

        try:
            parsed = parse_qwen_json(raw_response)
            break
        except ValueError as exc:
            last_error = exc
            logger.warning("Invalid JSON from Qwen on attempt %d/%d: %s", attempt, max_attempts, exc)

    # 3F: Graceful degradation on Pass 1 failure/timeout -> GENERATION_UNAVAILABLE + retrieved sentences
    if parsed is None:
        context_items = _build_unverified_context_items(selected_sentences)
        ev_by_doc, cross_doc = _build_cross_document_analysis(context_items, [])
        return {
            "answer_id": None,
            "abstained": True,
            "retrieval_status": "OK",
            "detected_language": detected_lang,
            "response_language": response_lang,
            "is_code_mixed": is_code_mixed,
            "answer_text": "",
            "displayed_claims": [],
            "withheld_claims": [],
            "claims": [],
            "evidence": context_items,
            "evidence_by_document": ev_by_doc,
            "cross_document_analysis": cross_doc,
            "overall_status": "GENERATION_UNAVAILABLE",
            "confidence": "LOW",
            "degraded_reason": str(last_error) if last_error else "Model generation unavailable.",
            "retrieved_sources": retrieved_sources,
            "text_quality": text_quality,
            "verification_summary": {
                "claims_total": 0,
                "supported": 0,
                "partial": 0,
                "withheld": 0,
                "citations_rejected": 0,
                "excluded_garbled_sentences": text_quality["excluded_sentences"],
            },
            "verification": {
                "rejected_citations": 0,
                "max_semantic_score": diag.get("max_semantic_score"),
                "filtered_out_count": diag.get("filtered_out_count", 0),
            },
            **_empty_legacy_fields(),
        }

    # 4. Server-side sid verification & per-sentence claim validation (3C)
    raw_claims = parsed.get("claims", [])
    if not isinstance(raw_claims, list):
        raw_claims = []

    displayed_claims: List[Dict] = []
    withheld_claims: List[Dict] = []
    all_validated_claims: List[Dict] = []
    verified_evidence_by_sid: Dict[str, Dict] = {}
    citations_rejected = 0

    for item in raw_claims[:MAX_PASS1_CLAIMS]:
        if not isinstance(item, dict):
            citations_rejected += 1
            continue
        claim_text = str(item.get("claim", "") or "").strip()
        if not claim_text:
            citations_rejected += 1
            continue

        sids = _parse_claim_sids(item)
        cited_sents = _resolve_cited_sentences(sids, lookup_by_sid)
        if not cited_sents:
            citations_rejected += 1
            continue

        combined_quote = " ".join(s["text"] for s in cited_sents)
        primary = cited_sents[0]
        sid_label = ",".join(s["sid"] for s in cited_sents)

        # Stage 11: Heading-only or very-short sentence(s) cannot be the sole evidence for a claim
        if not any(s.get("substantive", True) for s in cited_sents):
            claim_record = {
                "sid": sid_label,
                "claim": claim_text,
                "status": "UNSUPPORTED",
                "strength": "NONE",
                "reason": "Cited evidence is only a heading or too short to support a factual claim.",
                "label": "",
                "source": primary["source"],
                "page": primary["page"],
                "chunk_id": primary["chunk_id"],
                "sources": [primary["source"]] if primary["source"] else [],
                "quote": combined_quote,
                "supporting_span": combined_quote,
                "verified_by": "server_validator",
            }
            all_validated_claims.append(claim_record)
            withheld_claims.append(claim_record)
            continue

        # Validate strictly against its own cited sentence(s) only (lexical: <1ms on CPU)
        cited_doc_items = [
            {
                "source": primary["source"],
                "page": primary["page"],
                "section": primary.get("section", ""),
                "chunk_id": primary["chunk_id"],
                "text": combined_quote,
            }
        ]
        validation = validate_claim_against_evidence(
            claim_text,
            cited_doc_items,
            use_llm_entailment=ENABLE_LLM_ENTAILMENT,
            use_embeddings=False,
        )
        st = validation["status"]
        claim_record = {
            "sid": sid_label,
            "claim": claim_text,
            "status": st,
            "strength": validation["strength"],
            "reason": validation["reason"],
            "label": "weaker match / paraphrase" if st == "PARTIALLY_SUPPORTED" else "",
            "source": primary["source"],
            "page": primary["page"],
            "chunk_id": primary["chunk_id"],
            "sources": [primary["source"]] if primary["source"] else [],
            "quote": combined_quote,
            "supporting_span": combined_quote,
            "verified_by": "server_validator",
        }
        all_validated_claims.append(claim_record)

        if st in {"SUPPORTED", "PARTIALLY_SUPPORTED"}:
            displayed_claims.append(claim_record)
            for s in cited_sents:
                if s["sid"] not in verified_evidence_by_sid:
                    reg = get_document_meta(s["source"])
                    verified_evidence_by_sid[s["sid"]] = {
                        "sid": s["sid"],
                        "source": s["source"],
                        "title": reg["title"],
                        "doc_type": reg["doc_type"],
                        "page": s["page"],
                        "section": s.get("section", ""),
                        "chunk_id": s["chunk_id"],
                        "quote": s["text"],
                        "finding": s["text"],
                        "text": s["text"],
                        "verified": True,
                    }
        else:
            withheld_claims.append(claim_record)

    supported_count = sum(1 for c in displayed_claims if c["status"] == "SUPPORTED")
    partial_count = sum(1 for c in displayed_claims if c["status"] == "PARTIALLY_SUPPORTED")
    withheld_count = len(withheld_claims)

    verification_summary = {
        "claims_total": len(all_validated_claims),
        "supported": supported_count,
        "partial": partial_count,
        "withheld": withheld_count,
        "citations_rejected": citations_rejected,
        "excluded_garbled_sentences": text_quality["excluded_sentences"],
    }

    # 5. Zero surviving claims -> ABSTAINED_NO_VERIFIED_CLAIMS + unverified context
    if not displayed_claims:
        context_items = _build_unverified_context_items(selected_sentences)
        ev_by_doc, cross_doc = _build_cross_document_analysis(context_items, all_validated_claims)
        return {
            "answer_id": None,
            "abstained": True,
            "retrieval_status": "OK",
            "detected_language": detected_lang,
            "response_language": response_lang,
            "is_code_mixed": is_code_mixed,
            "answer_text": "",
            "displayed_claims": [],
            "withheld_claims": withheld_claims,
            "claims": all_validated_claims,
            "evidence": context_items,
            "evidence_by_document": ev_by_doc,
            "cross_document_analysis": cross_doc,
            "overall_status": "ABSTAINED_NO_VERIFIED_CLAIMS",
            "confidence": "LOW",
            "retrieved_sources": retrieved_sources,
            "text_quality": text_quality,
            "verification_summary": verification_summary,
            "verification": {
                "rejected_citations": citations_rejected,
                "verified_evidence_count": 0,
                "validated_claims_count": len(all_validated_claims),
                "max_semantic_score": diag.get("max_semantic_score"),
                "filtered_out_count": diag.get("filtered_out_count", 0),
            },
            **_empty_legacy_fields(),
        }

    # 6. Compose answer_text server-side strictly from displayed claims (3D)
    answer_text = "\n".join(c["claim"] for c in displayed_claims)
    verified_evidence = list(verified_evidence_by_sid.values())
    ev_by_doc, cross_doc = _build_cross_document_analysis(verified_evidence, all_validated_claims)

    if supported_count == len(displayed_claims) and withheld_count == 0:
        overall_status = "SUPPORTED"
        confidence = "HIGH" if all(c.get("strength") == "HIGH" for c in displayed_claims) else "MEDIUM"
    else:
        overall_status = "PARTIALLY_SUPPORTED"
        confidence = "MEDIUM" if supported_count > 0 else "LOW"

    answer_id = secrets.token_urlsafe(24)
    _store_verified_answer(answer_id, displayed_claims, owner_id=user_id)

    payload = {
        "answer_id": answer_id,
        "cached": False,
        "abstained": False,
        "retrieval_status": "OK",
        "detected_language": detected_lang,
        "response_language": response_lang,
        "is_code_mixed": is_code_mixed,
        "answer_text": answer_text,
        "displayed_claims": displayed_claims,
        "withheld_claims": withheld_claims,
        "claims": all_validated_claims,
        "evidence": verified_evidence,
        "evidence_by_document": ev_by_doc,
        "cross_document_analysis": cross_doc,
        "overall_status": overall_status,
        "confidence": confidence,
        "retrieved_sources": retrieved_sources,
        "text_quality": text_quality,
        "verification_summary": verification_summary,
        "verification": {
            "rejected_citations": citations_rejected,
            "verified_evidence_count": len(verified_evidence),
            "validated_claims_count": len(all_validated_claims),
            "max_semantic_score": diag.get("max_semantic_score"),
            "filtered_out_count": diag.get("filtered_out_count", 0),
        },
        **_empty_legacy_fields(),
    }

    if QUERY_ANSWER_CACHE_MAX > 0:
        with _QUERY_ANSWER_LOCK:
            _QUERY_ANSWER_CACHE[cache_key] = copy.deepcopy(payload)
            _QUERY_ANSWER_CACHE.move_to_end(cache_key)
            while len(_QUERY_ANSWER_CACHE) > QUERY_ANSWER_CACHE_MAX:
                _QUERY_ANSWER_CACHE.popitem(last=False)

    return payload


# =============================================================
# PASS 2: VERIFIED-CLAIM TRANSLATION WITH INTEGRITY CHECKS (3E)
# =============================================================

def _number_multiset(text: str) -> Counter:
    """Normalized multiset of numeric values (Indic digits normalized to ASCII)."""
    norm = normalize_text(text)
    nums = extract_numbers(norm)
    return Counter(round(val, 6) for val, _ in nums)


def _verify_translation_integrity(en_claim: str, translated: str) -> Tuple[bool, str]:
    """
    Verify translated claim preserves:
      1. Exact multiset of numbers (Indic digits normalized).
      2. Every Latin acronym of >= 2 uppercase letters in en_claim.
      3. Negation parity (EN/HI/TA/TE negation sets & conservative TA/TE suffixes).
      4. Quantifier scope (no universal-vs-partial flip across EN/HI/TA/TE sets).
    Note: HI/TA/TE word lists are dictionary-based and not native-speaker verified.
    """
    if not translated or not translated.strip():
        return False, "empty_translation"

    en_nums = _number_multiset(en_claim)
    tr_nums = _number_multiset(translated)
    if en_nums != tr_nums:
        return False, "number_mismatch"

    acronyms = set(_ACRONYM_RE.findall(en_claim))
    missing_acronyms = [acr for acr in acronyms if acr not in translated]
    if missing_acronyms:
        return False, f"missing_acronyms:{','.join(sorted(missing_acronyms))}"

    en_neg, en_unc = _count_negations_detailed(en_claim)
    tr_neg, tr_unc = _count_negations_detailed(translated)
    if (en_neg % 2) != (tr_neg % 2) or en_unc != tr_unc:
        return False, "negation_mismatch"

    en_toks = set(raw_tokens(en_claim))
    tr_toks = set(raw_tokens(translated))
    en_has_univ = bool(en_toks & _UNIVERSAL_QUANTIFIERS)
    tr_has_univ = bool(tr_toks & _UNIVERSAL_QUANTIFIERS)
    en_has_part = bool(en_toks & _PARTIAL_QUANTIFIERS)
    tr_has_part = bool(tr_toks & _PARTIAL_QUANTIFIERS)
    if (not en_has_univ and tr_has_univ) or (en_has_univ and not tr_has_univ and tr_has_part):
        return False, "quantifier_mismatch"
    if en_has_part and tr_has_univ and not en_has_univ:
        return False, "quantifier_mismatch"

    return True, "ok"


def translate_verified_claims(
    answer_id: str,
    lang: str,
    *,
    user_id: Optional[str] = None,
) -> Dict:
    """
    Translate server-cached verified claims for answer_id into target lang.
    Never translates caller-supplied text. Enforces owner binding when owner_id is set.
    """
    entry = get_cached_answer(answer_id)
    if entry is None:
        raise KeyError(f"Answer '{answer_id}' not found or expired.")
    owner_id = entry.get("owner_id")
    if owner_id is not None and owner_id != user_id:
        raise KeyError(f"Answer '{answer_id}' not found or expired.")

    target_code = (lang or "en").strip().lower()
    claims = entry["displayed_claims"][:MAX_PASS1_CLAIMS]

    if target_code == "en" or target_code not in _LANGUAGE_NAMES:
        return {
            "answer_id": answer_id,
            "lang": "en",
            "translation_status": "original",
            "claims": [
                {**c, "translated_claim": c["claim"], "translation_status": "original"}
                for c in claims
            ],
        }

    target_name = _LANGUAGE_NAMES[target_code]
    numbered = "\n".join(f"{i + 1}. {c['claim']}" for i, c in enumerate(claims))
    prompt = (
        f"Translate these verified policy claims into {target_name}.\n"
        'Return JSON: {"translations":["...", "..."]}\n'
        "Rules:\n"
        "- Preserve ALL numbers, percentages, and years exactly.\n"
        "- Preserve ALL English acronyms (like NEP, NTA, CUET, UDISE, SC, ST, OBC, NITI) in Latin capitals.\n"
        "- Return ONLY valid JSON with the exact same number of items. No markdown, no <think>.\n\n"
        f"CLAIMS:\n{numbered}"
    )

    try:
        raw = generate_response(
            prompt,
            format_json=True,
            num_predict=PASS2_NUM_PREDICT,
            num_ctx=PASS2_NUM_CTX,
            timeout_seconds=TRANSLATE_TIMEOUT_SECONDS,
        )
        parsed = parse_qwen_json(raw)
        translations = parsed.get("translations")
        if not isinstance(translations, list):
            raise ValueError("Missing translations list")
    except Exception as exc:
        logger.warning("Pass 2 translation failed for %s (%s): %s", answer_id, target_code, exc)
        return {
            "answer_id": answer_id,
            "lang": target_code,
            "translation_status": "unavailable",
            "claims": [
                {**c, "translated_claim": c["claim"], "translation_status": "unavailable"}
                for c in claims
            ],
        }

    out_claims: List[Dict] = []
    any_ok = False
    for idx, c in enumerate(claims):
        tr_text = str(translations[idx]).strip() if idx < len(translations) else ""
        # Strip echoed prompt list numbering ("1. ", "2) ") only if the source claim does not start with digits
        if tr_text and not re.match(r"^\s*\d+[.)]\s+", c["claim"]):
            tr_text = re.sub(r"^\s*\d+[.)]\s+", "", tr_text).strip()
        ok, _reason = _verify_translation_integrity(c["claim"], tr_text)
        if ok:
            any_ok = True
            out_claims.append({**c, "translated_claim": tr_text, "translation_status": "ok"})
        else:
            out_claims.append({**c, "translated_claim": c["claim"], "translation_status": "unavailable"})

    return {
        "answer_id": answer_id,
        "lang": target_code,
        "translation_status": "ok" if any_ok else "unavailable",
        "claims": out_claims,
    }
