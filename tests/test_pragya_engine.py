"""Tests for Stage 3 claim-first engine, sentence-ID citation verification, abstention, and graceful degradation."""

import json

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
    raw = '<think>internal reasoning</think>\n```json\n{"claims": [{"sid": "c5.s0", "claim": "Bus delays"}]}\n```'
    parsed = engine.parse_qwen_json(raw)
    assert parsed == {"claims": [{"sid": "c5.s0", "claim": "Bus delays"}]}


def test_sentence_sid_resolution_rejects_unknown_and_non_consecutive(monkeypatch):
    def fake_search(*_args, **_kwargs):
        return {
            "status": "OK",
            "results": SAMPLE_CHUNKS,
            "filtered_out_count": 0,
            "max_semantic_score": 0.78,
            "max_hybrid_score": 0.74,
        }

    llm_payload = {
        "claims": [
            {"sid": "c5.s0", "claim": "Several rural bus routes experienced service reductions."},
            {"sid": "c999.s0", "claim": "Fabricated chunk claim."},
            {"sid": "c5.s0,c9.s0", "claim": "Cross-chunk non-consecutive sid."},
        ]
    }
    monkeypatch.setattr(engine, "search_with_diagnostics", fake_search)
    monkeypatch.setattr(engine, "generate_response", lambda *_a, **_k: json.dumps(llm_payload))

    res = engine.analyze("How do rural bus routes affect attendance?")
    assert res["abstained"] is False
    assert res["verification_summary"]["citations_rejected"] == 2
    assert res["verification_summary"]["supported"] == 1
    assert len(res["displayed_claims"]) == 1
    assert res["evidence"][0]["sid"] == "c5.s0"
    assert res["evidence"][0]["verified"] is True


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
    assert result["overall_status"] == "NO_RELEVANT_EVIDENCE"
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

    # Claim 1 contradicts c5.s0 (50% vs 94%), Claim 2 matches c9.s0, Claim 3 has unknown sid
    llm_payload = {
        "claims": [
            {"sid": "c5.s0", "claim": "Attendance was recorded at 50%."},
            {"sid": "c9.s0", "claim": "Irregular transport causes students to arrive late to school."},
            {"sid": "c42.s0", "claim": "Made up chunk."},
        ]
    }
    monkeypatch.setattr(engine, "search_with_diagnostics", fake_search)
    monkeypatch.setattr(engine, "generate_response", lambda *_a, **_k: json.dumps(llm_payload))

    result = engine.analyze("How does transport affect attendance?")
    assert result["abstained"] is False
    assert result["verification_summary"]["citations_rejected"] == 1
    assert result["verification_summary"]["withheld"] == 1
    assert result["verification_summary"]["supported"] == 1
    statuses = {c["claim"]: c["status"] for c in result["claims"]}
    assert statuses["Attendance was recorded at 50%."] == "CONTRADICTED"
    assert statuses["Irregular transport causes students to arrive late to school."] == "SUPPORTED"
    assert "50%" not in result["answer_text"]
    assert "Irregular transport causes students to arrive late to school." in result["answer_text"]
    assert result["overall_status"] == "PARTIALLY_SUPPORTED"


def test_analyze_retries_malformed_json_then_degrades_to_generation_unavailable(monkeypatch):
    engine.clear_answer_cache()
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

    def bad_json(*_args, **_kwargs):
        attempts["count"] += 1
        return "not valid json at all"

    monkeypatch.setattr(engine, "generate_response", bad_json)

    res = engine.analyze("How does transport affect attendance?")
    assert attempts["count"] >= 2
    assert res["overall_status"] == "GENERATION_UNAVAILABLE"
    assert res["abstained"] is True
    assert len(res["evidence"]) >= 1
    assert all(ev["verified"] is False for ev in res["evidence"])
