"""Tests for multilingual, numerical, negation, and relation-aware claim validation."""

import pytest

from rag.evidence_validator import (
    check_numerical_consistency,
    check_polarity_consistency,
    check_relation_direction,
    validate_claim,
    validate_evidence,
)


def test_direct_supported_claim():
    evidence = (
        "Long travel distances, rough roads, and irregular bus services "
        "make regular school attendance difficult for rural students."
    )
    claim = "Long travel distances and irregular bus services make regular school attendance difficult."
    res = validate_evidence(claim, evidence)
    assert res["status"] == "SUPPORTED"
    assert res["strength"] in {"MEDIUM", "HIGH"}
    assert res["supporting_span"]


def test_negation_contradiction_rejected():
    evidence = "Irregular bus services cause students to arrive late to school."
    claim = "Irregular bus services do not cause students to arrive late to school."
    res = validate_evidence(claim, evidence)
    assert res["status"] == "CONTRADICTED"
    assert "negation_mismatch" in res["contradictions"]


def test_antonym_polarity_contradiction_rejected():
    evidence = "Rural school enrollment increased steadily across the district."
    claim = "Rural school enrollment decreased across the district."
    res = validate_evidence(claim, evidence)
    assert res["status"] == "CONTRADICTED"
    assert "antonym_mismatch" in res["contradictions"]


def test_numerical_contradiction_rejected():
    evidence = "The district recorded 94% school attendance during the 2019 academic year."
    claim = "The district recorded 85% school attendance during the 2019 academic year."
    res = validate_evidence(claim, evidence)
    assert res["status"] == "CONTRADICTED"
    assert "numerical_mismatch" in res["contradictions"]


def test_unverified_number_cannot_be_supported():
    evidence = "Several rural bus routes experienced service reductions during the term."
    claim = "42 rural bus routes experienced service reductions during the term."
    res = validate_evidence(claim, evidence)
    assert res["status"] != "SUPPORTED"
    assert "unverified_number" in res["contradictions"]


def test_reversed_subject_object_relationship_rejected():
    evidence = "Irregular bus services reduce rural school attendance."
    claim = "Rural school attendance reduces irregular bus services."
    res = validate_evidence(claim, evidence)
    assert res["status"] == "CONTRADICTED"
    assert "reversed_relation" in res["contradictions"]


def test_passive_vs_active_consistency_and_reversal():
    evidence = "School attendance delays are caused by irregular rural bus services."
    consistent_claim = "Irregular rural bus services cause school attendance delays."
    reversed_claim = "School attendance delays cause irregular rural bus services."

    assert check_relation_direction(consistent_claim, evidence)["consistent"] is True
    assert check_relation_direction(reversed_claim, evidence)["consistent"] is False
    assert validate_evidence(reversed_claim, evidence)["status"] == "CONTRADICTED"


def test_keyword_overlap_alone_does_not_assign_high_when_contradicted():
    evidence = "The policy makes midday meals mandatory in all government primary schools."
    claim = "The policy makes midday meals optional in all government primary schools."
    res = validate_evidence(claim, evidence)
    assert res["status"] == "CONTRADICTED"
    assert res["strength"] == "NONE"


def test_multilingual_hindi_validation():
    evidence = "ग्रामीण क्षेत्रों में अनियमित बस सेवा के कारण छात्रों की स्कूल उपस्थिति प्रभावित होती है और उपस्थिति 94% रही।"
    supported_claim = "ग्रामीण क्षेत्रों में अनियमित बस सेवा से छात्रों की स्कूल उपस्थिति प्रभावित होती है।"
    negated_claim = "ग्रामीण क्षेत्रों में अनियमित बस सेवा से छात्रों की स्कूल उपस्थिति प्रभावित नहीं होती है।"
    wrong_num_claim = "ग्रामीण क्षेत्रों में छात्रों की स्कूल उपस्थिति 60% रही।"

    res_ok = validate_evidence(supported_claim, evidence)
    res_neg = validate_evidence(negated_claim, evidence)
    res_num = validate_evidence(wrong_num_claim, evidence)

    assert res_ok["status"] == "SUPPORTED"
    assert res_neg["status"] == "CONTRADICTED"
    assert res_num["status"] == "CONTRADICTED"


def test_multilingual_tamil_validation():
    evidence = "கிராமப்புற பேருந்து சேவை தாமதத்தால் மாணவர்கள் பள்ளிக்கு தாமதமாக வருகின்றனர்."
    supported_claim = "கிராமப்புற பேருந்து சேவை தாமதத்தால் மாணவர்கள் பள்ளிக்கு தாமதமாக வருகின்றனர்."
    negated_claim = "கிராமப்புற பேருந்து சேவை தாமதத்தால் மாணவர்கள் பள்ளிக்கு தாமதமாக வருவதில்லை இல்லை."

    assert validate_evidence(supported_claim, evidence)["status"] == "SUPPORTED"
    assert validate_evidence(negated_claim, evidence)["status"] == "CONTRADICTED"


def test_multilingual_telugu_validation():
    evidence = "గ్రామీణ ప్రాంతాల్లో బస్సు సేవలు సక్రమంగా లేకపోవడం వల్ల విద్యార్థులు పాఠశాలకు ఆలస్యంగా వస్తున్నారు."
    supported_claim = "గ్రామీణ ప్రాంతాల్లో బస్సు సేవలు సక్రమంగా లేకపోవడం వల్ల విద్యార్థులు పాఠశాలకు ఆలస్యంగా వస్తున్నారు."
    negated_claim = "గ్రామీణ ప్రాంతాల్లో బస్సు సేవలు విద్యార్థులు పాఠశాలకు ఆలస్యంగా రావడానికి కారణం కాదు."

    assert validate_evidence(supported_claim, evidence)["status"] == "SUPPORTED"
    assert validate_evidence(negated_claim, evidence)["status"] == "CONTRADICTED"


def test_validate_claim_aggregates_conflicting_chunks():
    chunks = [
        {"source": "a.pdf", "page": 1, "chunk_id": 0, "text": "District attendance reached 94% in 2019."},
        {"source": "b.pdf", "page": 2, "chunk_id": 1, "text": "District attendance reached 72% in 2019."},
    ]
    res = validate_claim("District attendance reached 94% in 2019.", chunks)
    assert res["status"] == "PARTIALLY_SUPPORTED"
    assert res["strength"] == "LOW"


def test_percentage_claim_not_contradicted_by_year_in_other_chunk():
    chunks = [
        {"source": "policy.pdf", "page": 2, "chunk_id": 1, "text": "The district recorded 94% school attendance during the current academic year."},
        {"source": "policy.pdf", "page": 3, "chunk_id": 2, "text": "A similar education access issue was documented in the district in 2019."},
    ]
    res = validate_claim("The district recorded 94% school attendance during the current academic year.", chunks)
    assert res["status"] == "SUPPORTED"


# ---------------------------------------------------------------------------
# Stage 2 Unit Tests (2a-2f): General Positive & Negative Cases
# ---------------------------------------------------------------------------

def test_2a_relevance_floor_off_topic_different_year_is_unsupported():
    ev = "Municipal water pipelines were repaired across three wards in 2018."
    claim_off_topic = "Coastal fishing fleets expanded by 15% in 2023."
    claim_on_topic = "Municipal water pipelines were repaired across three wards in 2023."

    assert validate_evidence(claim_off_topic, ev)["status"] == "UNSUPPORTED"
    assert validate_evidence(claim_on_topic, ev)["status"] == "CONTRADICTED"


def test_2b_clause_level_number_binding():
    ev = "Solar output reached 45% in 2019, and fell to 38% in 2022."
    swapped_claim = "Solar output reached 45% in 2022."
    bound_claim = "Solar output reached 45% in 2019."

    assert validate_evidence(swapped_claim, ev)["status"] == "CONTRADICTED"
    assert validate_evidence(bound_claim, ev)["status"] == "SUPPORTED"


def test_2c_quantifier_scope_escalation_en_and_hi():
    ev_en = "Some public clinics (30%) operate overnight emergency wards."
    escalated_en = "All public clinics operate overnight emergency wards."
    faithful_en = "Some public clinics operate overnight emergency wards."

    assert validate_evidence(escalated_en, ev_en)["status"] != "SUPPORTED"
    assert validate_evidence(escalated_en, ev_en)["status"] == "CONTRADICTED"
    assert validate_evidence(faithful_en, ev_en)["status"] == "SUPPORTED"

    ev_hi = "कुछ प्राथमिक विद्यालयों में पुस्तकालय उपलब्ध हैं।"
    escalated_hi = "सभी प्राथमिक विद्यालयों में पुस्तकालय उपलब्ध हैं।"
    assert validate_evidence(escalated_hi, ev_hi)["status"] != "SUPPORTED"


def test_2d_embeddings_upgrade_only_to_partially_supported():
    import numpy as np

    chunks = [{"source": "c.pdf", "page": 1, "chunk_id": 0, "text": "Village transit delays cause tardiness."}]
    high_sim_embed = lambda texts: np.asarray([[1.0, 0.0] for _ in texts], dtype="float32")
    low_sim_embed = lambda texts: np.asarray(
        [[1.0, 0.0] if i == 0 else [0.0, 1.0] for i, _ in enumerate(texts)], dtype="float32"
    )

    res_high = validate_claim(
        "Unreliable buses make pupils late.",
        chunks,
        use_embeddings=True,
        embed_fn=high_sim_embed,
    )
    assert res_high["status"] == "PARTIALLY_SUPPORTED"
    assert res_high["status"] != "SUPPORTED"

    res_low = validate_claim(
        "Unreliable buses make pupils late.",
        chunks,
        use_embeddings=True,
        embed_fn=low_sim_embed,
    )
    assert res_low["status"] == "UNSUPPORTED"


def test_2e_tamil_and_telugu_agglutinative_negation():
    ev_ta = "கிராம மருத்துவமனைகள் இரவில் திறக்கின்றன."
    neg_ta = "கிராம மருத்துவமனைகள் இரவில் திறப்பதில்லை."
    assert validate_evidence(neg_ta, ev_ta)["status"] in {"CONTRADICTED", "PARTIALLY_SUPPORTED"}
    assert validate_evidence(neg_ta, ev_ta)["status"] != "SUPPORTED"
    assert validate_evidence(ev_ta, ev_ta)["status"] == "SUPPORTED"

    ev_te = "గ్రామ ఆసుపత్రులు రాత్రిపూట తెరుచుకుంటాయి."
    neg_te = "గ్రామ ఆసుపత్రులు రాత్రిపూట తెరవడంలేదు."
    assert validate_evidence(neg_te, ev_te)["status"] in {"CONTRADICTED", "PARTIALLY_SUPPORTED"}
    assert validate_evidence(neg_te, ev_te)["status"] != "SUPPORTED"
    assert validate_evidence(ev_te, ev_te)["status"] == "SUPPORTED"


def test_2f_llm_entailment_parses_think_and_fences(monkeypatch):
    from rag import evidence_validator as ev_mod

    fenced = (
        "<think>checking span</think>\n```json\n"
        '{"verdict": "SUPPORTED", "supporting_span": "public clinics operate overnight", "reason": "direct"}\n'
        "```"
    )
    monkeypatch.setattr("llm.qwen.generate_response", lambda *_a, **_k: fenced)
    ok = ev_mod._llm_entailment_check(
        "Public clinics operate overnight.",
        "Several public clinics operate overnight emergency wards.",
    )
    assert ok is not None and ok["verdict"] == "SUPPORTED"

    bad = (
        '{"verdict": "SUPPORTED", "supporting_span": "nonexistent fabricated quote", "reason": "guess"}'
    )
    monkeypatch.setattr("llm.qwen.generate_response", lambda *_a, **_k: bad)
    assert ev_mod._llm_entailment_check("Public clinics operate overnight.", "Several public clinics operate overnight.") is None


def test_26e_spelled_out_english_numbers():
    ev = "Each regional depot is supervised by three transport inspectors."
    claim_match_word = "Each regional depot is supervised by three transport inspectors."
    claim_match_digit = "Each regional depot is supervised by 3 transport inspectors."
    claim_conflict = "Each regional depot is supervised by seven transport inspectors."
    claim_compound = "Each regional depot is supervised by twenty-four transport inspectors."
    ev_compound = "Each regional depot is supervised by 24 transport inspectors."

    assert validate_evidence(claim_match_word, ev)["status"] == "SUPPORTED"
    assert validate_evidence(claim_match_digit, ev)["status"] == "SUPPORTED"
    assert validate_evidence(claim_conflict, ev)["status"] == "CONTRADICTED"
    assert validate_evidence(claim_compound, ev_compound)["status"] == "SUPPORTED"
