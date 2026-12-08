"""
PRAGYA Evidence-Grounded Policy Intelligence Engine.

Server-controlled pipeline:
    1. Retrieve evidence with relevance threshold diagnostics.
    2. Abstain cleanly when no index exists or no evidence passes relevance thresholds.
    3. Prompt local Qwen for structured JSON with bounded retries on malformed JSON.
    4. Verify every LLM citation, chunk ID, source, page, and quotation server-side
       against the actual retrieved chunks.
    5. Extract and independently validate every factual claim server-side using
       rag.evidence_validator (numerical, negation, reversed-relation, multilingual).
    6. Construct final evidence, claim statuses, overall_status, and confidence
       strictly from server-verified results.
"""

from __future__ import annotations

import json
import logging
import re
from typing import Dict, List, Optional, Tuple

from backend.config import (
    ASK_TOP_K,
    ENABLE_LLM_ENTAILMENT,
    ENABLE_QUERY_REWRITE,
    LLM_JSON_RETRIES,
)
from llm.qwen import UpstreamLLMError, generate_response
from rag.evidence_validator import (
    normalize_text,
    split_sentences,
    validate_claim as validate_claim_against_evidence,
)
from rag.language_utils import detect_language
from rag.pdf_retriever import search_with_diagnostics

logger = logging.getLogger("pragya.engine")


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
# SERVER-SIDE CITATION & QUOTATION VERIFICATION
# =============================================================

def _normalize_for_quote(text: str) -> str:
    return re.sub(r"\s+", " ", normalize_text(text).lower()).strip()


def _quote_exists_in_chunk(quote: str, chunk_text: str) -> bool:
    """Check whether a quoted span actually exists verbatim in the retrieved chunk."""
    q = _normalize_for_quote(quote).strip('"\'“”‘’')
    if not q or len(q) < 4:
        return False
    c = _normalize_for_quote(chunk_text)
    return q in c


def verify_citations(
    llm_evidence: List,
    retrieved_chunks: List[Dict],
) -> Tuple[List[Dict], List[Dict]]:
    """
    Verify LLM-suggested citations strictly against actual retrieved chunks.

    Returns:
        (verified_evidence, rejected_citations)

    Every returned evidence item is built from the authoritative retrieved chunk
    metadata (source, page, section, chunk_id, text). Fabricated chunk IDs,
    unretrieved sources, mismatched pages, and non-existent quotations are rejected.
    """
    by_source_and_chunk: Dict[Tuple[str, int], Dict] = {}
    by_chunk_id: Dict[int, Dict] = {}
    for chunk in retrieved_chunks:
        cid = chunk.get("chunk_id")
        src = str(chunk.get("source", ""))
        if cid is not None:
            try:
                cid_int = int(cid)
            except (TypeError, ValueError):
                continue
            by_source_and_chunk[(src, cid_int)] = chunk
            by_chunk_id[cid_int] = chunk

    verified_by_key: Dict[Tuple[str, int], Dict] = {}
    rejected: List[Dict] = []

    if isinstance(llm_evidence, list):
        for item in llm_evidence:
            if not isinstance(item, dict):
                rejected.append({"reason": "non_dict_citation"})
                continue

            raw_cid = item.get("chunk_id")
            raw_source = str(item.get("source", "") or "").strip()
            raw_page = item.get("page")
            raw_quote = str(item.get("quote", "") or "").strip()
            raw_finding = str(item.get("finding", "") or "").strip()

            try:
                cid_int = int(raw_cid)
            except (TypeError, ValueError):
                rejected.append({"source": raw_source, "chunk_id": raw_cid, "reason": "invalid_chunk_id"})
                continue

            # Must match an actually retrieved chunk
            chunk = by_source_and_chunk.get((raw_source, cid_int))
            if chunk is None:
                # Check if chunk_id existed under a different source -> reject mismatched source
                if cid_int in by_chunk_id:
                    rejected.append({"source": raw_source, "chunk_id": cid_int, "reason": "source_mismatch"})
                else:
                    rejected.append({"source": raw_source, "chunk_id": cid_int, "reason": "unretrieved_chunk_id"})
                continue

            # Page must match retrieved metadata if provided
            actual_page = chunk.get("page")
            if raw_page is not None and actual_page is not None:
                try:
                    if int(raw_page) != int(actual_page):
                        rejected.append({
                            "source": raw_source,
                            "chunk_id": cid_int,
                            "page": raw_page,
                            "expected_page": actual_page,
                            "reason": "page_mismatch",
                        })
                        continue
                except (TypeError, ValueError):
                    rejected.append({"source": raw_source, "chunk_id": cid_int, "reason": "invalid_page"})
                    continue

            # If the LLM supplied an explicit quotation, verify it verbatim against chunk text
            chunk_text = chunk.get("text", "")
            verified_quote = ""
            if raw_quote:
                if _quote_exists_in_chunk(raw_quote, chunk_text):
                    verified_quote = raw_quote
                else:
                    rejected.append({
                        "source": raw_source,
                        "chunk_id": cid_int,
                        "reason": "fabricated_quote",
                    })
                    continue

            # Validate finding against this specific chunk so fabricated findings are not presented as evidence
            finding_text = raw_finding
            if finding_text:
                check = validate_claim_against_evidence(finding_text, [chunk])
                if check["status"] in {"UNSUPPORTED", "CONTRADICTED"}:
                    # Replace unverified finding with an authoritative excerpt from the chunk
                    finding_text = chunk_text[:320].strip()
            else:
                finding_text = verified_quote or chunk_text[:320].strip()

            key = (chunk["source"], cid_int)
            verified_by_key[key] = {
                "source": chunk["source"],
                "page": actual_page,
                "section": chunk.get("section", ""),
                "chunk_id": cid_int,
                "finding": finding_text,
                "quote": verified_quote,
                "text": chunk_text,
                "semantic_score": chunk.get("semantic_score"),
                "hybrid_score": chunk.get("hybrid_score"),
                "verified": True,
            }

    # Always build final evidence from verified retrieved chunks (never empty if retrieved chunks exist)
    verified_evidence = list(verified_by_key.values())
    if not verified_evidence:
        for chunk in retrieved_chunks:
            verified_evidence.append({
                "source": chunk.get("source", ""),
                "page": chunk.get("page"),
                "section": chunk.get("section", ""),
                "chunk_id": chunk.get("chunk_id"),
                "finding": (chunk.get("text", "")[:320]).strip(),
                "quote": "",
                "text": chunk.get("text", ""),
                "semantic_score": chunk.get("semantic_score"),
                "hybrid_score": chunk.get("hybrid_score"),
                "verified": True,
            })

    return verified_evidence, rejected


# =============================================================
# SERVER-SIDE CLAIM EXTRACTION & VALIDATION
# =============================================================

def extract_and_validate_claims(
    llm_result: Dict,
    retrieved_chunks: List[Dict],
) -> List[Dict]:
    """
    Extract factual claims and validate every claim server-side against retrieved chunks.

    LLM-supplied status/confidence labels are never treated as authoritative.
    """
    raw_claims = llm_result.get("claims", [])
    claim_texts: List[str] = []

    if isinstance(raw_claims, list):
        for item in raw_claims:
            if isinstance(item, dict):
                text = str(item.get("claim", "") or "").strip()
                if text:
                    claim_texts.append(text)
            elif isinstance(item, str) and item.strip():
                claim_texts.append(item.strip())

    # If the model omitted claims, extract factual sentences from connection/potential_issue
    if not claim_texts:
        fallback_text = str(llm_result.get("connection", "") or "").strip()
        if not fallback_text:
            fallback_text = str(llm_result.get("potential_issue", "") or "").strip()
        for sent in split_sentences(fallback_text):
            if len(sent.split()) >= 4:
                claim_texts.append(sent)

    validated_claims: List[Dict] = []
    for text in claim_texts[:10]:
        validation = validate_claim_against_evidence(
            text,
            retrieved_chunks,
            use_llm_entailment=ENABLE_LLM_ENTAILMENT,
        )
        supporting = validation.get("supporting_evidence") or validation.get("partial_evidence") or []
        verified_sources = sorted({str(item["source"]) for item in supporting if item.get("source")})
        supporting_span = supporting[0].get("supporting_span", "") if supporting else ""

        validated_claims.append({
            "claim": text,
            "status": validation["status"],
            "strength": validation["strength"],
            "reason": validation["reason"],
            "sources": verified_sources,
            "supporting_span": supporting_span,
            "verified_by": "server_validator",
        })

    return validated_claims


def _compute_overall_status_and_confidence(
    validated_claims: List[Dict],
    retrieved_chunks: List[Dict],
) -> Tuple[str, str]:
    """Deterministically compute overall_status and confidence from server-verified claims."""
    if not retrieved_chunks or not validated_claims:
        return "UNSUPPORTED", "LOW"

    statuses = [c["status"] for c in validated_claims]
    strengths = [c.get("strength", "LOW") for c in validated_claims]

    if all(s == "SUPPORTED" for s in statuses):
        overall_status = "SUPPORTED"
        confidence = "HIGH" if all(st == "HIGH" for st in strengths) else "MEDIUM"
    elif all(s == "CONTRADICTED" for s in statuses):
        overall_status = "CONTRADICTED"
        confidence = "LOW"
    elif any(s == "CONTRADICTED" for s in statuses):
        overall_status = "PARTIALLY_SUPPORTED" if any(s == "SUPPORTED" for s in statuses) else "CONTRADICTED"
        confidence = "LOW"
    elif all(s == "UNSUPPORTED" for s in statuses):
        overall_status = "UNSUPPORTED"
        confidence = "LOW"
    else:
        overall_status = "PARTIALLY_SUPPORTED"
        confidence = "MEDIUM" if any(s == "SUPPORTED" for s in statuses) else "LOW"

    return overall_status, confidence


def _build_cross_document_analysis(
    verified_evidence: List[Dict],
    validated_claims: List[Dict],
) -> Tuple[List[Dict], Dict]:
    """Group verified evidence by source document and summarize multi-document synthesis."""
    grouped: Dict[str, List[Dict]] = {}
    for item in verified_evidence:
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

    conflicting_claims = [c["claim"] for c in validated_claims if c.get("status") == "CONTRADICTED"]
    analysis = {
        "multi_document": len(evidence_by_document) > 1,
        "document_count": len(evidence_by_document),
        "documents_compared": [g["source"] for g in evidence_by_document],
        "has_conflicts": len(conflicting_claims) > 0,
        "conflicting_claims": conflicting_claims,
    }
    return evidence_by_document, analysis


# =============================================================
# ABSTENTION RESPONSE
# =============================================================

def _abstention_response(
    query: str,
    retrieval_status: str,
    diag: Dict,
    detected_language: str = "en",
    is_code_mixed: bool = False,
    response_language: str = "en",
) -> Dict:
    if retrieval_status in {"NO_INDEX", "NO_DOCUMENTS"}:
        message = (
            "No indexed policy documents are available yet. "
            "Upload or index PDF documents before asking questions."
        )
    else:
        message = (
            "The indexed documents do not contain sufficiently relevant evidence "
            "to answer this question reliably."
        )

    return {
        "abstained": True,
        "retrieval_status": retrieval_status,
        "detected_language": detected_language,
        "response_language": response_language,
        "is_code_mixed": is_code_mixed,
        "potential_issue": message,
        "evidence": [],
        "evidence_by_document": [],
        "cross_document_analysis": {
            "multi_document": False,
            "document_count": 0,
            "documents_compared": [],
            "has_conflicts": False,
            "conflicting_claims": [],
        },
        "connection": message,
        "historical_signal": "NONE",
        "potential_policy_gap": "NONE",
        "claims": [],
        "overall_status": "UNSUPPORTED",
        "confidence": "LOW",
        "what_to_investigate_next": "Upload or index documents relevant to this query and retry.",
        "retrieved_sources": [],
        "verification": {
            "rejected_citations": 0,
            "max_semantic_score": diag.get("max_semantic_score"),
            "filtered_out_count": diag.get("filtered_out_count", 0),
        },
    }


# =============================================================
# MAIN ANALYSIS FUNCTION
# =============================================================

_LANGUAGE_NAMES = {
    "en": "English",
    "hi": "Hindi (Devanagari script)",
    "ta": "Tamil",
    "te": "Telugu",
}


def analyze(query: str, language: str = "en") -> Dict:
    """Run evidence-grounded analysis with relevance abstention and server-side verification."""
    cleaned_query = (query or "").strip()
    if not cleaned_query:
        return {"error": "Query cannot be empty.", "retrieved_sources": []}

    lang_info = detect_language(cleaned_query)
    detected_lang = lang_info.get("language", "en")
    is_code_mixed = bool(lang_info.get("is_code_mixed", False))
    requested_lang = (language or "en").strip().lower()
    if requested_lang in {"hi", "ta", "te"}:
        response_lang = requested_lang
    elif requested_lang == "auto" or detected_lang in {"hi", "ta", "te"}:
        response_lang = detected_lang
    else:
        response_lang = "en"

    # ---------------------------------------------------------
    # STEP 1: RETRIEVE EVIDENCE WITH RELEVANCE THRESHOLDS
    # ---------------------------------------------------------
    diag = search_with_diagnostics(
        cleaned_query,
        top_k=ASK_TOP_K,
        enable_rewrite=ENABLE_QUERY_REWRITE,
    )
    retrieval_status = diag["status"]
    results = diag["results"]

    if retrieval_status in {"NO_INDEX", "NO_DOCUMENTS", "NO_RELEVANT_EVIDENCE"} or not results:
        return _abstention_response(
            cleaned_query,
            retrieval_status,
            diag,
            detected_language=detected_lang,
            is_code_mixed=is_code_mixed,
            response_language=response_lang,
        )

    # ---------------------------------------------------------
    # STEP 2: CONSTRUCT EVIDENCE CONTEXT
    # ---------------------------------------------------------
    evidence_parts = []
    for index, item in enumerate(results, start=1):
        evidence_parts.append(
            f"EVIDENCE {index}\n"
            f"SOURCE: {item.get('source', '')}\n"
            f"PAGE: {item.get('page', '')}\n"
            f"CHUNK ID: {item.get('chunk_id', '')}\n"
            f"TEXT:\n{item.get('text', '')}\n"
            "----------------------------------------"
        )
    evidence_text = "\n\n".join(evidence_parts)

    target_lang = _LANGUAGE_NAMES.get(response_lang, "English")
    lang_rule = (
        f"7. Write explanatory fields (potential_issue, connection, historical_signal, potential_policy_gap, what_to_investigate_next) in {target_lang}, "
        "while preserving official policy/scheme names, numbers, dates, and exact verbatim source quotations in their original document language."
        if target_lang != "English"
        else "7. Keep explanations concise and grounded in English, preserving exact numbers, dates, and official policy terms."
    )

    distinct_docs = sorted({str(item.get("source", "")) for item in results if item.get("source")})
    cross_doc_rule = (
        f"8. Multiple documents were retrieved ({', '.join(distinct_docs)}). Attribute each finding to its specific document and explicitly note any differences or conflicts across documents."
        if len(distinct_docs) > 1
        else "8. State clearly if any aspect of the user's question is missing from the retrieved passages rather than speculating."
    )

    prompt = f"""You are PRAGYA, an evidence-grounded public policy intelligence engine.
Analyze the user query using ONLY the supplied evidence.

USER QUERY:
{cleaned_query}

RETRIEVED EVIDENCE:
{evidence_text}

RULES:
1. Use ONLY the supplied evidence. Do not use outside knowledge.
2. Do not invent facts, dates, statistics, organizations, locations, or events.
3. Every citation MUST use an exact source, page, and chunk_id from RETRIEVED EVIDENCE.
4. Include an exact verbatim "quote" copied from the referenced chunk text.
5. Clearly distinguish direct facts from inference; never speculate when evidence is missing.
6. Return exactly one valid JSON object, with no Markdown, no code fences, and no <think> tags.
{lang_rule}
{cross_doc_rule}

Use this exact JSON structure:
{{
  "potential_issue": "one concise potential issue grounded in evidence",
  "evidence": [
    {{
      "source": "exact filename from RETRIEVED EVIDENCE",
      "page": 1,
      "chunk_id": 0,
      "quote": "exact verbatim quote from the chunk",
      "finding": "what the evidence directly establishes"
    }}
  ],
  "connection": "how the evidence connects",
  "historical_signal": "historical evidence or NONE",
  "potential_policy_gap": "possible gap clearly marked as inference, or NONE",
  "claims": [
    {{
      "claim": "atomic factual claim directly stated from the evidence",
      "sources": ["exact filename"]
    }}
  ],
  "what_to_investigate_next": "one evidence-based investigation step"
}}"""

    # ---------------------------------------------------------
    # STEP 3: GENERATE QWEN RESPONSE WITH BOUNDED JSON RETRIES
    # ---------------------------------------------------------
    parsed: Optional[Dict] = None
    last_parse_error: Optional[Exception] = None
    max_attempts = 1 + max(0, LLM_JSON_RETRIES)

    for attempt in range(1, max_attempts + 1):
        try:
            raw_response = generate_response(prompt)
        except UpstreamLLMError:
            raise
        except Exception as exc:
            raise UpstreamLLMError(f"Qwen generation failed: {exc}") from exc

        try:
            parsed = parse_qwen_json(raw_response)
            break
        except ValueError as exc:
            last_parse_error = exc
            logger.warning(
                "Invalid JSON from Qwen on attempt %d/%d: %s",
                attempt,
                max_attempts,
                exc,
            )

    if parsed is None:
        raise UpstreamLLMError(f"Model returned invalid structured JSON after {max_attempts} attempt(s): {last_parse_error}")

    # ---------------------------------------------------------
    # STEP 4: SERVER-SIDE CITATION & CLAIM VERIFICATION
    # ---------------------------------------------------------
    verified_evidence, rejected_citations = verify_citations(
        parsed.get("evidence", []),
        results,
    )
    validated_claims = extract_and_validate_claims(parsed, results)
    overall_status, confidence = _compute_overall_status_and_confidence(
        validated_claims,
        results,
    )
    evidence_by_document, cross_document_analysis = _build_cross_document_analysis(
        verified_evidence,
        validated_claims,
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

    return {
        "abstained": False,
        "retrieval_status": "OK",
        "detected_language": detected_lang,
        "response_language": response_lang,
        "is_code_mixed": is_code_mixed,
        "potential_issue": str(parsed.get("potential_issue") or "Not identified"),
        "evidence": verified_evidence,
        "evidence_by_document": evidence_by_document,
        "cross_document_analysis": cross_document_analysis,
        "connection": str(parsed.get("connection") or ""),
        "historical_signal": str(parsed.get("historical_signal") or "NONE"),
        "potential_policy_gap": str(parsed.get("potential_policy_gap") or "NONE"),
        "claims": validated_claims,
        "overall_status": overall_status,
        "confidence": confidence,
        "what_to_investigate_next": str(parsed.get("what_to_investigate_next") or ""),
        "retrieved_sources": retrieved_sources,
        "verification": {
            "rejected_citations": len(rejected_citations),
            "rejected_citation_details": rejected_citations,
            "verified_evidence_count": len(verified_evidence),
            "validated_claims_count": len(validated_claims),
            "max_semantic_score": diag.get("max_semantic_score"),
            "filtered_out_count": diag.get("filtered_out_count", 0),
        },
    }
