"""Tests for server-side citation verification, claim validation, abstention, and JSON parsing."""

import json
import pytest

from llm.qwen import UpstreamLLMError
from reasoning import pragya_engine as engine


SAMPLE_CHUNKS = [
    {
        "source": "transport_report.pdf",
        "page": 12,
        "section": "Rural Connectivity",
        "chunk_id": 5,
        "text": "Several rural bus routes experienced service reductions, and attendance was recorded at 94%.",
        "semantic_score": 0.78,
        "hybrid_score": 0.74,
        "distance": 0.78,
    },
    {
        "source": "education_report.pdf",
        "page": 4,
        "section": "Attendance",
        "chunk_id": 9,
        "text": "Parents reported that irregular transport causes students to arrive late to school.",
        "semantic_score": 0.72,
        "hybrid_score": 0.69,
        "distance": 0.72,
    },
]


def test_parse_qwen_json_strips_think_and_fences():
    raw = '<think>internal reasoning</think>\n```json\n{"potential_issue": "Bus delays"}\n```'
    parsed = engine.parse_qwen_json(raw)
    assert parsed == {"potential_issue": "Bus delays"}


def test_verify_citations_rejects_fabricated_chunk_page_and_quote():
    llm_citations = [
        # Valid citation with verbatim quote
        {
            "source": "transport_report.pdf",
            "page": 12,
            "chunk_id": 5,
            "quote": "rural bus routes experienced service reductions",
            "finding": "Rural bus routes experienced service reductions.",
        },
        # Fabricated chunk_id
        {
            "source": "transport_report.pdf",
            "page": 12,
            "chunk_id": 999,
            "quote": "rural bus routes",
            "finding": "Fake chunk.",
        },
        # Mismatched page
        {
            "source": "transport_report.pdf",
            "page": 99,
            "chunk_id": 5,
            "quote": "rural bus routes",
            "finding": "Wrong page.",
        },
        # Fabricated quote
        {
            "source": "education_report.pdf",
            "page": 4,
            "chunk_id": 9,
            "quote": "helicopter transport was introduced",
            "finding": "Fabricated quote.",
        },
    ]

    verified, rejected = engine.verify_citations(llm_citations, SAMPLE_CHUNKS)
    assert len(verified) == 1
    assert verified[0]["source"] == "transport_report.pdf"
    assert verified[0]["chunk_id"] == 5
    assert verified[0]["page"] == 12
    assert len(rejected) == 3
    reasons = {r["reason"] for r in rejected}
    assert reasons == {"unretrieved_chunk_id", "page_mismatch", "fabricated_quote"}


def test_analyze_abstains_when_no_relevant_evidence(monkeypatch):
    called = {"llm": False}

    def fake_search(*_args, **_kwargs):
        return {
            "status": "NO_RELEVANT_EVIDENCE",
            "results": [],
            "filtered_out_count": 5,
            "max_semantic_score": 0.12,
            "max_hybrid_score": 0.09,
        }

    def fake_llm(*_args, **_kwargs):
        called["llm"] = True
        return "{}"

    monkeypatch.setattr(engine, "search_with_diagnostics", fake_search)
    monkeypatch.setattr(engine, "generate_response", fake_llm)

    result = engine.analyze("What is the weather on Mars?")
    assert result["abstained"] is True
    assert result["retrieval_status"] == "NO_RELEVANT_EVIDENCE"
    assert result["overall_status"] == "UNSUPPORTED"
    assert result["confidence"] == "LOW"
    assert called["llm"] is False


def test_analyze_overrides_llm_claim_status_with_server_validation(monkeypatch):
    def fake_search(*_args, **_kwargs):
        return {
            "status": "OK",
            "results": SAMPLE_CHUNKS,
            "filtered_out_count": 0,
            "max_semantic_score": 0.78,
            "max_hybrid_score": 0.74,
        }

    # LLM falsely claims 50% attendance is SUPPORTED and cites a fake chunk
    llm_payload = {
        "potential_issue": "Transport barriers",
        "evidence": [
            {
                "source": "transport_report.pdf",
                "page": 12,
                "chunk_id": 5,
                "quote": "attendance was recorded at 94%",
                "finding": "Attendance was recorded at 94%.",
            },
            {
                "source": "nonexistent.pdf",
                "page": 1,
                "chunk_id": 42,
                "quote": "made up",
                "finding": "Made up.",
            },
        ],
        "connection": "Bus service reductions affect school commute.",
        "claims": [
            {"claim": "Attendance was recorded at 50%.", "status": "SUPPORTED"},
            {"claim": "Irregular transport causes students to arrive late to school.", "status": "SUPPORTED"},
        ],
        "overall_status": "SUPPORTED",
        "confidence": "HIGH",
    }

    monkeypatch.setattr(engine, "search_with_diagnostics", fake_search)
    monkeypatch.setattr(engine, "generate_response", lambda *_a, **_k: json.dumps(llm_payload))

    result = engine.analyze("How does transport affect attendance?")
    assert result["abstained"] is False
    assert result["verification"]["rejected_citations"] == 1
    # Claim 1 (50% vs 94%) must be flagged CONTRADICTED server-side -> overall_status downgraded
    statuses = {c["claim"]: c["status"] for c in result["claims"]}
    assert statuses["Attendance was recorded at 50%."] == "CONTRADICTED"
    assert statuses["Irregular transport causes students to arrive late to school."] == "SUPPORTED"
    assert result["overall_status"] == "PARTIALLY_SUPPORTED"


def test_analyze_retries_malformed_json_then_raises_upstream_error(monkeypatch):
    attempts = {"count": 0}

    monkeypatch.setattr(
        engine,
        "search_with_diagnostics",
        lambda *_a, **_k: {
            "status": "OK",
            "results": SAMPLE_CHUNKS,
            "filtered_out_count": 0,
            "max_semantic_score": 0.78,
            "max_hybrid_score": 0.74,
        },
    )

    def bad_llm(*_a, **_k):
        attempts["count"] += 1
        return "not valid json at all"

    monkeypatch.setattr(engine, "generate_response", bad_llm)
    monkeypatch.setattr(engine, "LLM_JSON_RETRIES", 2)

    with pytest.raises(UpstreamLLMError):
        engine.analyze("Explain transport barriers")

    assert attempts["count"] == 3
