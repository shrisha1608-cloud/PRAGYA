"""Stage 5 tests: document registry metadata and PRAGYA_INCLUDE_DEMO_DOCS filtering."""

from __future__ import annotations

import json
from unittest.mock import patch

from backend import document_registry as reg_mod
from reasoning import pragya_engine as engine


def test_registry_metadata_for_official_and_demo_documents():
    demo = reg_mod.get_document_meta("PRAGYA_Rural_Education_Transport_Policy_Brief.pdf")
    assert demo["doc_type"] == "demo"
    assert demo["official_url"] is None

    niti = reg_mod.get_document_meta("School-Education-System-in-India.pdf")
    assert niti["doc_type"] == "official"
    assert niti["publisher"] == "NITI Aayog"
    assert niti["official_url"] is None

    nta = reg_mod.get_document_meta("077194aa2083f03594da53e3723382ad.pdf")
    assert nta["doc_type"] == "official"
    assert "National Common Entrance Testing" in nta["title"]
    assert nta["official_url"] is None


def test_include_demo_docs_default_false_in_production_and_true_in_dev(monkeypatch):
    monkeypatch.delenv("PRAGYA_INCLUDE_DEMO_DOCS", raising=False)
    monkeypatch.setenv("PRAGYA_ENV", "production")
    assert reg_mod.should_include_demo_docs() is False

    monkeypatch.setenv("PRAGYA_ENV", "development")
    assert reg_mod.should_include_demo_docs() is True

    monkeypatch.setenv("PRAGYA_ENV", "production")
    monkeypatch.setenv("PRAGYA_INCLUDE_DEMO_DOCS", "true")
    assert reg_mod.should_include_demo_docs() is True


def test_demo_chunks_filtered_after_retrieval_before_packaging(monkeypatch):
    monkeypatch.setenv("PRAGYA_ENV", "production")
    monkeypatch.delenv("PRAGYA_INCLUDE_DEMO_DOCS", raising=False)

    mock_diag = {
        "status": "OK",
        "max_semantic_score": 0.78,
        "filtered_out_count": 0,
        "results": [
            {
                "source": "PRAGYA_Rural_Education_Transport_Policy_Brief.pdf",
                "page": 2,
                "section": "Demo",
                "chunk_id": 1,
                "text": "The district recorded 94% school attendance during the current academic year.",
                "semantic_score": 0.78,
                "hybrid_score": 0.80,
            },
            {
                "source": "School-Education-System-in-India.pdf",
                "page": 36,
                "section": "Data",
                "chunk_id": 40,
                "text": "UDISE+ provides the primary statistical base for India's school education analysis.",
                "semantic_score": 0.70,
                "hybrid_score": 0.72,
            },
        ],
    }

    captured_prompt = {}

    def fake_llm(prompt, **_kw):
        captured_prompt["text"] = prompt
        return json.dumps({
            "claims": [{"sid": "c40.s0", "claim": "UDISE+ provides the primary statistical base for India's school education analysis."}]
        })

    with patch.object(engine, "search_with_diagnostics", return_value=mock_diag), \
         patch.object(engine, "generate_response", side_effect=fake_llm):
        res = engine.analyze("What dataset provides the primary statistical base?")

    assert "94% school attendance" not in captured_prompt["text"]
    assert "[S1] UDISE+ provides the primary statistical base" in captured_prompt["text"]
    assert res["abstained"] is False
    assert res["evidence"][0]["sid"] == "c40.s0"
    assert res["evidence"][0]["doc_type"] == "official"
    assert "School Education System in India" in res["evidence"][0]["title"]
