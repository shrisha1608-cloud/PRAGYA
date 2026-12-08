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
