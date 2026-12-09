"""Stage 3G unit and integration tests for claim-first answers, text-quality guard, splitter, and Pass 2 translation."""

from __future__ import annotations

import json
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from backend import auth as auth_mod
from backend import main as main_mod
from llm.qwen import UpstreamLLMError
from rag.text_quality import (
    garble_ratio,
    is_garbled_chunk,
    is_garbled_sentence,
    package_sentences,
    split_sentences_smart,
)
from reasoning import pragya_engine as engine


# ---------------------------------------------------------------------------
# 3A & 3B: Text-quality guard and smart sentence splitter
# ---------------------------------------------------------------------------

def test_splitter_edge_cases_en_hi_ta_decimals_ranges_acronyms():
    en = (
        "Fig. 3.33 shows 81.5% in 2024-25. Dr. I.V. Rao noted e.g. Rs. 500 per pupil, "
        "i.e. No. 4 priority under U.P. guidelines etc., for schools. Next sentence!"
    )
    sents = split_sentences_smart(en)
    assert len(sents) == 3
    assert "81.5%" in sents[0] and "2024-25" in sents[0]
    assert "Dr. I.V. Rao" in sents[1] and "Rs. 500" in sents[1] and "U.P." in sents[1]
    assert sents[2] == "Next sentence!"

    hi = "भारत में शिक्षा सुधार आवश्यक है। नई नीति 2020 लागू हुई॥ क्या यह सफल रही?"
    assert len(split_sentences_smart(hi)) == 3

    ta = "பள்ளிக் கல்வி தரம் உயர வேண்டும். ஆசிரியர் பயிற்சி அவசியம்!"
    assert len(split_sentences_smart(ta)) == 2


def test_garbled_sentences_excluded_and_chunk_flagged():
    garbled = "NTA needs to GHYHORS\x03D\x03VHFXUH\x03SURWRFRO\x03WKDW\x03JXDUDQWHHV\x03FRQÞGHQWLDOLW\\."
    clean = "NTA should conduct regular training programs for staff."
    chunks = [
        {"source": "nta.pdf", "page": 83, "chunk_id": 188, "section": "Sec", "text": f"{garbled} {clean}"}
    ]
    assert is_garbled_sentence(garbled) is True
    assert is_garbled_sentence(clean) is False
    assert is_garbled_chunk(chunks[0]["text"]) is True
    assert garble_ratio(clean) == 0.0

    selected, _, tq = package_sentences(chunks, "NTA staff training")
    assert len(selected) == 1
    assert selected[0]["text"] == clean
    assert tq["excluded_sentences"] == 1
    assert tq["affected_sources_pages"] == [{"source": "nta.pdf", "page": 83}]


# ---------------------------------------------------------------------------
# 3C & 3D: Claim-first engine behaviors
# ---------------------------------------------------------------------------

def _mock_diag_two_sentences():
    return {
        "status": "OK",
        "max_semantic_score": 0.78,
        "filtered_out_count": 0,
        "results": [
            {
                "source": "brief.pdf",
                "page": 2,
                "section": "Attendance",
                "chunk_id": 10,
                "text": (
                    "The district recorded 94% school attendance during 2019. "
                    "Several rural bus routes experienced service reductions during the term."
                ),
                "semantic_score": 0.78,
                "hybrid_score": 0.80,
            }
        ],
    }


def test_hallucinated_claim_with_valid_sid_is_withheld_and_old_fields_empty(monkeypatch):
    monkeypatch.setattr(engine, "search_with_diagnostics", lambda *_a, **_k: _mock_diag_two_sentences())
    llm_out = json.dumps({
        "claims": [
            {"sid": "c10.s0", "claim": "The district recorded 40% school attendance during 2019."}
        ]
    })
    monkeypatch.setattr(engine, "generate_response", lambda *_a, **_k: llm_out)

    res = engine.analyze("What was school attendance?")
    assert res["overall_status"] == "ABSTAINED_NO_VERIFIED_CLAIMS"
    assert res["abstained"] is True
    assert res["answer_text"] == ""
    assert len(res["withheld_claims"]) == 1
    assert res["withheld_claims"][0]["status"] == "CONTRADICTED"
    assert len(res["evidence"]) == 2
    assert all(ev["verified"] is False for ev in res["evidence"])
    assert all(ev["label"] == "retrieved context, not cited by the model" for ev in res["evidence"])
    # Old legacy fields present and empty
    for f in ("potential_issue", "connection", "historical_signal", "potential_policy_gap", "what_to_investigate_next"):
        assert res[f] == ""


def test_mixed_claims_supported_partial_and_withheld(monkeypatch):
    monkeypatch.setattr(engine, "search_with_diagnostics", lambda *_a, **_k: _mock_diag_two_sentences())
    llm_out = json.dumps({
        "claims": [
            {"sid": "c10.s0", "claim": "The district recorded 94% school attendance during 2019."},
            {"sid": "c10.s1", "claim": "Rural bus routes faced service cuts in remote areas."},
            {"sid": "c10.s0", "claim": "The district recorded 12% school attendance during 2019."},
        ]
    })
    monkeypatch.setattr(engine, "generate_response", lambda *_a, **_k: llm_out)

    res = engine.analyze("Attendance and rural bus routes")
    assert res["abstained"] is False
    assert res["verification_summary"]["supported"] == 1
    assert res["verification_summary"]["partial"] == 1
    assert res["verification_summary"]["withheld"] == 1
    assert any(c["label"] == "weaker match / paraphrase" for c in res["displayed_claims"])
    assert "94%" in res["answer_text"]
    assert "12%" not in res["answer_text"]


def test_generation_unavailable_returns_context_and_200(monkeypatch):
    monkeypatch.setattr(engine, "search_with_diagnostics", lambda *_a, **_k: _mock_diag_two_sentences())
    monkeypatch.setattr(engine, "generate_response", lambda *_a, **_k: (_ for _ in ()).throw(UpstreamLLMError("timeout")))

    res = engine.analyze("Attendance?")
    assert res["overall_status"] == "GENERATION_UNAVAILABLE"
    assert res["abstained"] is True
    assert len(res["evidence"]) == 2
    assert all(ev["verified"] is False for ev in res["evidence"])


# ---------------------------------------------------------------------------
# 3E: Pass 2 translation integrity checks & endpoint
# ---------------------------------------------------------------------------

def test_translation_numeric_and_acronym_checks_and_timeout_fallback(monkeypatch):
    engine.clear_answer_cache()
    monkeypatch.setattr(engine, "search_with_diagnostics", lambda *_a, **_k: {
        "status": "OK",
        "max_semantic_score": 0.80,
        "filtered_out_count": 0,
        "results": [{
            "source": "niti.pdf", "page": 212, "section": "NEP", "chunk_id": 7,
            "text": "NEP 2020 mainstreams vocational education for 40% of students under UDISE.",
            "semantic_score": 0.80, "hybrid_score": 0.82,
        }],
    })
    monkeypatch.setattr(engine, "generate_response", lambda *_a, **_k: json.dumps({
        "claims": [{"sid": "c7.s0", "claim": "NEP 2020 mainstreams vocational education for 40% of students under UDISE."}]
    }))
    ans = engine.analyze("NEP 2020 vocational education")
    aid = ans["answer_id"]
    assert aid is not None

    # 1. Valid Hindi translation preserving 2020, 40% (even with Devanagari digits), NEP, UDISE
    monkeypatch.setattr(engine, "generate_response", lambda *_a, **_k: json.dumps({
        "translations": ["NEP 2020 के तहत UDISE में ४०% छात्रों के लिए व्यावसायिक शिक्षा मुख्यधारा में है।"]
    }))
    ok_tr = engine.translate_verified_claims(aid, "hi")
    assert ok_tr["translation_status"] == "ok"
    assert ok_tr["claims"][0]["translation_status"] == "ok"

    # 2. Numeric mismatch (40% -> 80%) -> fallback to English with translation_status="unavailable"
    monkeypatch.setattr(engine, "generate_response", lambda *_a, **_k: json.dumps({
        "translations": ["NEP 2020 के तहत UDISE में 80% छात्रों के लिए व्यावसायिक शिक्षा है।"]
    }))
    bad_num = engine.translate_verified_claims(aid, "hi")
    assert bad_num["translation_status"] == "unavailable"
    assert bad_num["claims"][0]["translated_claim"] == ans["displayed_claims"][0]["claim"]

    # 3. Missing acronym (dropped UDISE) -> fallback to English
    monkeypatch.setattr(engine, "generate_response", lambda *_a, **_k: json.dumps({
        "translations": ["NEP 2020 में 40% छात्रों के लिए व्यावसायिक शिक्षा है।"]
    }))
    bad_acr = engine.translate_verified_claims(aid, "hi")
    assert bad_acr["translation_status"] == "unavailable"

    # 4. Timeout fallback -> returns English with translation_status="unavailable"
    monkeypatch.setattr(engine, "generate_response", lambda *_a, **_k: (_ for _ in ()).throw(UpstreamLLMError("timeout")))
    tout = engine.translate_verified_claims(aid, "ta")
    assert tout["translation_status"] == "unavailable"
    assert tout["claims"][0]["translated_claim"] == ans["displayed_claims"][0]["claim"]


def test_translate_claims_endpoint_auth_and_404(tmp_path, monkeypatch):
    monkeypatch.setattr(auth_mod, "AUTH_USERS_FILE", tmp_path / "users.json")
    client = TestClient(main_mod.app)
    # Unauthenticated -> 401
    assert client.post("/translate-claims", json={"answer_id": "12345678", "lang": "hi"}).status_code == 401

    reg = client.post("/auth/register", json={"email": "u@example.com", "password": "Password!123", "name": "U"})
    headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}
    # Unknown answer_id -> 404
    assert client.post("/translate-claims", headers=headers, json={"answer_id": "nonexistent123", "lang": "hi"}).status_code == 404


# ---------------------------------------------------------------------------
# Stage 3.1 Tests (3.1c-3.1f)
# ---------------------------------------------------------------------------

def test_31c_translate_claims_cross_user_returns_404(tmp_path, monkeypatch):
    engine.clear_answer_cache()
    monkeypatch.setattr(auth_mod, "AUTH_USERS_FILE", tmp_path / "users.json")
    monkeypatch.setattr(engine, "search_with_diagnostics", lambda *_a, **_k: _mock_diag_two_sentences())
    monkeypatch.setattr(engine, "generate_response", lambda *_a, **_k: json.dumps({
        "claims": [{"sid": "c10.s0", "claim": "The district recorded 94% school attendance during 2019."}]
    }))

    client = TestClient(main_mod.app)
    r1 = client.post("/auth/register", json={"email": "alice@example.com", "password": "Password!123", "name": "Alice"})
    r2 = client.post("/auth/register", json={"email": "bob@example.com", "password": "Password!123", "name": "Bob"})
    h_alice = {"Authorization": f"Bearer {r1.json()['access_token']}"}
    h_bob = {"Authorization": f"Bearer {r2.json()['access_token']}"}

    ask = client.post("/ask", headers=h_alice, json={"question": "What was attendance?"})
    assert ask.status_code == 200
    aid = ask.json()["answer_id"]
    assert aid and len(aid) >= 24

    # Bob cannot translate Alice's answer_id -> 404
    bob_tr = client.post("/translate-claims", headers=h_bob, json={"answer_id": aid, "lang": "hi"})
    assert bob_tr.status_code == 404

    # Alice can translate her own answer_id -> 200
    monkeypatch.setattr(engine, "generate_response", lambda *_a, **_k: json.dumps({
        "translations": ["2019 के दौरान जिले में 94% स्कूल उपस्थिति दर्ज की गई।"]
    }))
    alice_tr = client.post("/translate-claims", headers=h_alice, json={"answer_id": aid, "lang": "hi"})
    assert alice_tr.status_code == 200
    assert alice_tr.json()["translation_status"] == "ok"


def test_31d_translation_guard_negation_and_quantifier_checks():
    en_pos = "Some rural bus routes experienced service reductions in 2019."
    # Valid Hindi translation (preserves 2019, positive polarity, partial quantifier 'कुछ')
    ok_hi = "2019 में कुछ ग्रामीण बस मार्गों में सेवा में कमी आई।"
    assert engine._verify_translation_integrity(en_pos, ok_hi)[0] is True

    # Negation flipped in Hindi ('नहीं') -> rejected
    neg_hi = "2019 में कुछ ग्रामीण बस मार्गों में सेवा में कमी नहीं आई।"
    assert engine._verify_translation_integrity(en_pos, neg_hi) == (False, "negation_mismatch")

    # Quantifier escalated in Hindi ('कुछ' -> 'सभी') -> rejected
    esc_hi = "2019 में सभी ग्रामीण बस मार्गों में सेवा में कमी आई।"
    assert engine._verify_translation_integrity(en_pos, esc_hi) == (False, "quantifier_mismatch")


def test_31e_metrics_counts_generation_unavailable_as_failure_not_success_or_abstention(tmp_path, monkeypatch):
    from backend import metrics_store

    monkeypatch.setattr(metrics_store, "RUNTIME_METRICS_FILE", tmp_path / "rt.json")
    metrics_store.record_ask_outcome({"abstained": True, "overall_status": "GENERATION_UNAVAILABLE"}, 120000.0)
    metrics_store.record_ask_outcome({"abstained": True, "overall_status": "NO_RELEVANT_EVIDENCE"}, 50.0)
    metrics_store.record_ask_outcome({"abstained": False, "overall_status": "SUPPORTED", "evidence": [{"sid": "c0.s0"}], "claims": []}, 400.0)

    live = metrics_store.get_live_metrics()
    assert live["retrieval"]["total_queries"] == 3
    assert live["retrieval"]["failures"] == 1
    assert live["retrieval"]["abstentions"] == 1
    assert live["retrieval"]["successful_retrievals"] == 1


def test_31f_no_relevant_evidence_returns_abstention_status_not_unsupported(monkeypatch):
    monkeypatch.setattr(engine, "search_with_diagnostics", lambda *_a, **_k: {
        "status": "NO_RELEVANT_EVIDENCE", "results": [], "filtered_out_count": 4,
        "max_semantic_score": 0.20, "max_hybrid_score": 0.15,
    })
    res = engine.analyze("Quantum teleportation?")
    assert res["abstained"] is True
    assert res["overall_status"] == "NO_RELEVANT_EVIDENCE"
    assert res["overall_status"] != "UNSUPPORTED"
