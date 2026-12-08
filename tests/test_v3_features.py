"""Tests for PRAGYA V3 features: citation verification, CONTRADICTED status, multilingual utils, cross-doc synthesis, source inspector, and live/offline metrics separation."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend import main as backend_main
from backend import metrics_store
from rag.evidence_validator import validate_claim
from rag.language_utils import detect_language, is_cross_document_query
from reasoning.pragya_engine import analyze


# ---------------------------------------------------------------------------
# Phase 3: Explicit CONTRADICTED status
# ---------------------------------------------------------------------------

def test_contradicted_status_on_numerical_mismatch():
    evidence = [
        {
            "source": "policy_brief.pdf",
            "page": 2,
            "chunk_id": 1,
            "text": "The rural attendance rate reached 94% in 2019 across participating schools.",
        }
    ]
    res = validate_claim("The rural attendance rate reached 42% in 2019 across participating schools.", evidence)
    assert res["status"] == "CONTRADICTED"


def test_contradicted_status_on_negation_conflict():
    evidence = [
        {
            "source": "nta_report.pdf",
            "page": 10,
            "chunk_id": 5,
            "text": "The committee recommended that outsourcing of test centre operations should not be allowed.",
        }
    ]
    res = validate_claim("The committee recommended that outsourcing of test centre operations should be allowed.", evidence)
    assert res["status"] == "CONTRADICTED"


# ---------------------------------------------------------------------------
# Phase 4: Multilingual detection & code-mixing
# ---------------------------------------------------------------------------

def test_detect_language_english_hindi_tamil_telugu_and_codemixed():
    assert detect_language("What is the National Education Policy 2020?")["language"] == "en"
    hi = detect_language("राष्ट्रीय शिक्षा नीति 2020 के मुख्य उद्देश्य क्या हैं?")
    assert hi["language"] == "hi"
    assert hi["is_code_mixed"] is False

    ta = detect_language("இந்திய பள்ளிக் கல்வி அமைப்பின் முக்கிய பரிந்துரைகள் என்ன?")
    assert ta["language"] == "ta"

    te = detect_language("భారతదేశంలో పాఠశాల విద్య నాణ్యతను మెరుగుపరచడానికి సూచనలు ఏమిటి?")
    assert te["language"] == "te"

    mixed = detect_language("NEP 2020 और NTA exam reform के बारे में बताएं")
    assert mixed["language"] == "hi"
    assert mixed["is_code_mixed"] is True


# ---------------------------------------------------------------------------
# Phase 6: Cross-document detection & synthesis
# ---------------------------------------------------------------------------

def test_cross_document_query_detection():
    assert is_cross_document_query("Compare NEP 2020 recommendations across both reports.") is True
    assert is_cross_document_query("What is the difference between NTA and NITI Aayog findings?") is True
    assert is_cross_document_query("What is the attendance percentage in 2019?") is False


def test_engine_cross_document_grouping_and_hindi_auto_language():
    mock_diag = {
        "status": "OK",
        "max_semantic_score": 0.72,
        "filtered_out_count": 0,
        "results": [
            {
                "source": "doc_a.pdf",
                "page": 10,
                "section": "Reform",
                "chunk_id": 1,
                "text": "NEP 2020 emphasizes foundational literacy and numeracy across primary schools.",
                "semantic_score": 0.72,
                "hybrid_score": 0.75,
            },
            {
                "source": "doc_b.pdf",
                "page": 24,
                "section": "Testing",
                "chunk_id": 2,
                "text": "The NTA committee aligns entrance testing reforms with NEP 2020 principles.",
                "semantic_score": 0.68,
                "hybrid_score": 0.70,
            },
        ],
    }
    mock_llm_json = json.dumps({
        "potential_issue": "NEP 2020 alignment across school and entrance testing reforms.",
        "evidence": [
            {
                "source": "doc_a.pdf",
                "page": 10,
                "chunk_id": 1,
                "quote": "NEP 2020 emphasizes foundational literacy and numeracy",
                "finding": "NEP 2020 emphasizes foundational literacy and numeracy across primary schools.",
            },
            {
                "source": "doc_b.pdf",
                "page": 24,
                "chunk_id": 2,
                "quote": "aligns entrance testing reforms with NEP 2020 principles",
                "finding": "The NTA committee aligns entrance testing reforms with NEP 2020 principles.",
            },
            {
                "source": "fake_doc.pdf",
                "page": 999,
                "chunk_id": 999,
                "quote": "fabricated quote",
                "finding": "fabricated finding",
            },
        ],
        "connection": "Both documents reference NEP 2020.",
        "historical_signal": "NONE",
        "potential_policy_gap": "NONE",
        "claims": [
            {"claim": "NEP 2020 emphasizes foundational literacy and numeracy across primary schools.", "sources": ["doc_a.pdf"]},
            {"claim": "The NTA committee aligns entrance testing reforms with NEP 2020 principles.", "sources": ["doc_b.pdf"]},
        ],
        "what_to_investigate_next": "Review state-level NEP implementation.",
    })

    with patch("reasoning.pragya_engine.search_with_diagnostics", return_value=mock_diag), \
         patch("reasoning.pragya_engine.generate_response", return_value=mock_llm_json):
        res = analyze("NEP 2020 and NTA exam की तुलना दोनों रिपोर्ट में करें", language="en")

    assert res["abstained"] is False
    assert res["detected_language"] == "hi"
    assert res["response_language"] == "hi"
    assert res["is_code_mixed"] is True
    assert res["verification"]["rejected_citations"] == 1
    assert res["cross_document_analysis"]["multi_document"] is True
    assert res["cross_document_analysis"]["document_count"] == 2
    assert len(res["evidence_by_document"]) == 2


# ---------------------------------------------------------------------------
# Phase 3 & 7: Source Page Inspector API & Live vs Offline Metrics API
# ---------------------------------------------------------------------------

def test_document_page_inspector_endpoint(tmp_path: Path):
    meta_file = tmp_path / "metadata_pdf.json"
    meta_file.write_text(
        json.dumps([
            {"source": "sample.pdf", "page": 3, "chunk_id": 12, "section": "Sec 1", "text": "Chunk twelve text."},
            {"source": "sample.pdf", "page": 3, "chunk_id": 11, "section": "Sec 1", "text": "Chunk eleven text."},
            {"source": "sample.pdf", "page": 4, "chunk_id": 13, "section": "Sec 2", "text": "Page four text."},
        ]),
        encoding="utf-8",
    )

    client = TestClient(backend_main.app)
    with patch("rag.pdf_vector_store._resolve_active_files", return_value=(tmp_path / "idx.faiss", meta_file)):
        ok = client.get("/documents/sample.pdf/page/3")
        assert ok.status_code == 200
        body = ok.json()
        assert body["source"] == "sample.pdf"
        assert body["page"] == 3
        assert body["chunk_count"] == 2
        assert [c["chunk_id"] for c in body["chunks"]] == [11, 12]
        assert "Chunk eleven text." in body["full_text"]

        missing = client.get("/documents/sample.pdf/page/99")
        assert missing.status_code == 404

        invalid = client.get("/documents/sample.pdf/page/0")
        assert invalid.status_code == 400


def test_metrics_endpoint_separates_live_and_offline(tmp_path: Path, monkeypatch):
    runtime_file = tmp_path / "runtime_metrics.json"
    eval_file = tmp_path / "eval_report.json"
    eval_file.write_text(
        json.dumps({
            "generated_at": "2026-12-08T00:00:00Z",
            "dataset_size": 35,
            "metrics": {"recall_at_1": 0.9, "recall_at_3": 0.94, "mrr": 0.92},
            "per_question": [{"id": "Q1"}],
        }),
        encoding="utf-8",
    )
    monkeypatch.setattr(metrics_store, "RUNTIME_METRICS_FILE", runtime_file)
    monkeypatch.setattr(metrics_store, "EVAL_REPORT_FILE", eval_file)

    metrics_store.record_retrieval("OK")
    metrics_store.record_claim_validation("CONTRADICTED")

    client = TestClient(backend_main.app)
    resp = client.get("/metrics")
    assert resp.status_code == 200
    data = resp.json()
    assert data["success"] is True
    assert "knowledge_base" in data
    assert data["live_operational"]["retrieval"]["total_queries"] == 1
    assert data["live_operational"]["claims"]["contradicted"] == 1
    assert data["offline_evaluation"]["dataset_size"] == 35
    assert "per_question" not in data["offline_evaluation"]
