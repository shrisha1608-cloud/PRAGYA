"""Tests for Stage 11: heading/short evidence filter, Pass 2 list-prefix handling, opaque sentence labels."""

from __future__ import annotations

import json
from unittest.mock import patch

import pytest

from rag.text_quality import is_heading_or_short, package_sentences
from reasoning import pragya_engine as eng


# ----------------------------------------------------------------------------
# 1. Heading / very-short classification
# ----------------------------------------------------------------------------

@pytest.mark.parametrize(
    "text",
    [
        "SCHOOL EDUCATION IN INDIA: A TEMPORAL ANALYSIS",      # ALL CAPS title (the real NITI p.39 chunk)
        "Systemic Challenges and Academic Challenges",          # Title Case heading, no terminal punctuation
        "Figure 4.1: List of Challenges",                       # caption
        "Table 4.1: Percentage of Schools",                     # caption
        "Teacher Vacancies",                                    # very short
        "Chapter 4",                                            # very short
        "అధ్యాయం 4 విద్య",                                      # very short (Telugu, 3 tokens)
    ],
)
def test_heading_or_short_detected(text):
    assert is_heading_or_short(text) is True


@pytest.mark.parametrize(
    "text",
    [
        "Enrolment increased from 48.29% in 2014-15 to 59.4% in 2024-25.",
        "GER rose to 81.3% in 2024-25.",                                   # short but a real factual sentence
        "The Committee recommends restructuring the National Testing Agency.",
        "(i) Teacher Vacancies India has a teaching workforce of approximately 1.01 Crore, serving across 14 lakh schools nationwide.",
        "భారతదేశంలో పాఠశాల విద్య ప్రాధాన్యతను పెంచడానికి ప్రభుత్వం అనేక చర్యలు తీసుకుంది.",
    ],
)
def test_substantive_sentences_not_flagged(text):
    assert is_heading_or_short(text) is False


def test_package_sentences_marks_substantive_flag():
    chunks = [{
        "source": "a.pdf", "page": 1, "chunk_id": 7, "section": "",
        "text": "Figure 4.1: List of Challenges. Enrolment increased from 48.29% in 2014-15 to 59.4% in 2024-25.",
    }]
    selected, by_sid, _ = package_sentences(chunks, "enrolment increase", max_chars=2400)
    flags = {s["text"]: s["substantive"] for s in by_sid.values()}
    assert any(not v for v in flags.values())
    assert any(v for v in flags.values())


# ----------------------------------------------------------------------------
# 2. Engine behaviour
# ----------------------------------------------------------------------------

def _diag(chunks):
    return {
        "status": "OK",
        "results": chunks,
        "max_semantic_score": 0.6,
        "max_hybrid_score": 0.5,
        "filtered_out_count": 0,
    }


def _chunk(cid, text, page=39):
    return {
        "source": "School-Education-System-in-India.pdf", "page": page, "chunk_id": cid,
        "section": "", "text": text, "semantic_score": 0.6, "hybrid_score": 0.5, "distance": 0.6,
    }


def test_heading_only_evidence_abstains_without_calling_llm():
    eng.clear_answer_cache()
    calls = {"n": 0}

    def fake_gen(*_a, **_k):
        calls["n"] += 1
        return '{"claims":[]}'

    diag = _diag([_chunk(42, "SCHOOL EDUCATION IN INDIA: A TEMPORAL ANALYSIS")])
    with patch.object(eng, "search_with_diagnostics", return_value=diag), \
         patch.object(eng, "generate_response", side_effect=fake_gen):
        res = eng.analyze("భారతదేశంలో పాఠశాల విద్య మరియు నమోదుపై ప్రధాన అంశాలు ఏమిటి?", language="te", user_id="u@x")

    assert calls["n"] == 0
    assert res["abstained"] is True
    assert res["overall_status"] == "ABSTAINED_NO_VERIFIED_CLAIMS"
    assert res["displayed_claims"] == []
    assert res["answer_text"] == ""
    assert res["text_quality"].get("non_substantive_only") is True


def test_claim_citing_only_heading_is_withheld_but_body_claim_survives():
    eng.clear_answer_cache()
    body = "Expanding access to schooling has long been a core priority in India's education policy."
    diag = _diag([_chunk(10, f"SCHOOL EDUCATION IN INDIA: A TEMPORAL ANALYSIS. {body}")])
    llm = json.dumps({"claims": [
        {"sid": "c10.s0", "claim": "SCHOOL EDUCATION IN INDIA: A TEMPORAL ANALYSIS"},
        {"sid": "c10.s1", "claim": body},
    ]})
    with patch.object(eng, "search_with_diagnostics", return_value=diag), \
         patch.object(eng, "generate_response", return_value=llm):
        res = eng.analyze("What is a core priority in India's education policy?", language="en", user_id="u@x")

    assert [c["claim"] for c in res["displayed_claims"]] == [body]
    withheld = res["withheld_claims"]
    assert len(withheld) == 1
    assert "heading" in withheld[0]["reason"].lower() or "short" in withheld[0]["reason"].lower()
    assert withheld[0]["status"] == "UNSUPPORTED"


def test_pair_of_heading_plus_body_sentence_is_allowed():
    eng.clear_answer_cache()
    body = "Expanding access to schooling has long been a core priority in India's education policy."
    diag = _diag([_chunk(10, f"SCHOOL EDUCATION IN INDIA: A TEMPORAL ANALYSIS. {body}")])
    llm = json.dumps({"claims": [{"sid": "c10.s0,c10.s1", "claim": body}]})
    with patch.object(eng, "search_with_diagnostics", return_value=diag), \
         patch.object(eng, "generate_response", return_value=llm):
        res = eng.analyze("What is a core priority in India's education policy?", language="en", user_id="u@x")
    assert len(res["displayed_claims"]) == 1


# ----------------------------------------------------------------------------
# 3. Pass 2 list-prefix handling (root cause of Telugu 'number_mismatch')
# ----------------------------------------------------------------------------

def _seed_answer(claim_text):
    eng.clear_answer_cache()
    eng._store_verified_answer(
        "aid-1",
        [{"sid": "c1.s0", "claim": claim_text, "status": "SUPPORTED"}],
        owner_id="u@x",
    )


def test_pass2_strips_echoed_list_prefix_and_accepts_translation():
    _seed_answer("The Ministry of Education launched NEP in 2020.")
    reply = json.dumps({"translations": ["1. విద్యా మంత్రిత్వ శాఖ 2020లో NEP ను ప్రారంభించింది."]})
    with patch.object(eng, "generate_response", return_value=reply):
        out = eng.translate_verified_claims("aid-1", "te", user_id="u@x")
    c = out["claims"][0]
    assert c["translation_status"] == "ok"
    assert not c["translated_claim"].lstrip().startswith("1.")
    assert "2020" in c["translated_claim"] and "NEP" in c["translated_claim"]


def test_pass2_still_rejects_genuine_number_mismatch():
    _seed_answer("Enrolment rose to 59.4% in 2024-25.")
    reply = json.dumps({"translations": ["1. నమోదు 2024-25లో 95.4% కి పెరిగింది."]})
    with patch.object(eng, "generate_response", return_value=reply):
        out = eng.translate_verified_claims("aid-1", "te", user_id="u@x")
    assert out["claims"][0]["translation_status"] == "unavailable"


def test_pass2_prefix_stripping_does_not_hide_missing_acronym():
    _seed_answer("NEP 2020 was launched by the Ministry of Education.")
    reply = json.dumps({"translations": ["1. జాతీయ విద్యా విధానం 2020 ప్రారంభించబడింది."]})
    with patch.object(eng, "generate_response", return_value=reply):
        out = eng.translate_verified_claims("aid-1", "te", user_id="u@x")
    assert out["claims"][0]["translation_status"] == "unavailable"


# ----------------------------------------------------------------------------
# 4. Opaque sentence labels (cause of off-by-one citations on 2_MultiEvidence_EN)
# ----------------------------------------------------------------------------

def _two_sentence_diag():
    s_a = "Low-income and disadvantaged students are disproportionately affected by teacher attrition."
    s_b = "Significant shortfalls in teacher availability continue to affect the delivery of quality education in rural regions."
    # chunk text with a leading sentence that is NOT packaged, so packaged sids start at s1 (as on the real query)
    text = f"Teacher availability remains a systemic challenge across states. {s_a} {s_b}"
    return _diag([_chunk(209, text, page=129)]), s_a, s_b


def test_prompt_uses_sequential_opaque_labels_not_chunk_sids():
    eng.clear_answer_cache()
    diag, s_a, s_b = _two_sentence_diag()
    seen = {}

    def fake_gen(prompt, **_k):
        seen["prompt"] = prompt
        return '{"claims":[]}'

    with patch.object(eng, "search_with_diagnostics", return_value=diag), \
         patch.object(eng, "generate_response", side_effect=fake_gen):
        eng.analyze("What challenges affect teacher availability?", language="en", user_id="u@x")

    p = seen["prompt"]
    assert "[S1]" in p and "[S2]" in p
    assert "c209.s" not in p
    assert "c0.s0" not in p


def test_opaque_label_citation_resolves_to_correct_sentence():
    eng.clear_answer_cache()
    diag, s_a, s_b = _two_sentence_diag()
    # Discover which label maps to s_b by reading the prompt, then cite it.
    state = {}

    def fake_gen(prompt, **_k):
        label = None
        for line in prompt.splitlines():
            if line.startswith("[S") and "shortfalls" in line:
                label = line[1:line.index("]")]
        state["label"] = label
        return json.dumps({"claims": [{"sid": label, "claim": s_b}]})

    with patch.object(eng, "search_with_diagnostics", return_value=diag), \
         patch.object(eng, "generate_response", side_effect=fake_gen):
        res = eng.analyze("What affects quality education in rural regions?", language="en", user_id="u@x")

    assert state["label"] is not None
    assert len(res["displayed_claims"]) == 1
    dc = res["displayed_claims"][0]
    assert dc["sid"].startswith("c209.s")          # internal sid exposed in the response
    assert "shortfalls" in dc["quote"]


def test_unknown_opaque_label_is_rejected_and_legacy_sid_still_accepted():
    eng.clear_answer_cache()
    diag, s_a, s_b = _two_sentence_diag()
    llm_unknown = json.dumps({"claims": [{"sid": "S99", "claim": s_b}]})
    with patch.object(eng, "search_with_diagnostics", return_value=diag), \
         patch.object(eng, "generate_response", return_value=llm_unknown):
        res = eng.analyze("What affects quality education in rural regions?", language="en", user_id="u@x")
    assert res["displayed_claims"] == []
    assert res["verification_summary"]["citations_rejected"] == 1

    eng.clear_answer_cache()
    llm_legacy = json.dumps({"claims": [{"sid": "c209.s2", "claim": s_b}]})
    with patch.object(eng, "search_with_diagnostics", return_value=diag), \
         patch.object(eng, "generate_response", return_value=llm_legacy):
        res2 = eng.analyze("What affects quality education in rural regions?", language="en", user_id="u@x")
    assert len(res2["displayed_claims"]) == 1


# ----------------------------------------------------------------------------
# 5. tools/record_demo_answers.py
# ----------------------------------------------------------------------------

def test_record_demo_answers_tool_labels_pre_verified_examples(tmp_path):
    from tools import record_demo_answers as rda

    qfile = tmp_path / "questions.json"
    qfile.write_text(json.dumps([{"question": "What is NEP 2020?", "language": "en"}]), encoding="utf-8")
    qs = rda.load_questions(qfile, limit=10)
    assert len(qs) == 1 and qs[0]["question"] == "What is NEP 2020?"

    fake_res = {
        "answer_id": "aid-demo",
        "overall_status": "SUPPORTED",
        "displayed_claims": [{"sid": "c0.s0", "claim": "NEP 2020 is India's education policy.", "status": "SUPPORTED"}],
        "withheld_claims": [],
    }
    out_file = tmp_path / "demo_answers.json"
    with patch.object(rda, "analyze", return_value=fake_res), \
         patch.object(rda, "get_index_health", return_value={"generation": 4}):
        payload = rda.record_demo_answers(questions=qs, output_path=out_file, include_translation=False)

    assert out_file.exists()
    assert payload["count"] == 1
    ex = payload["examples"][0]
    assert ex["label"] == "Pre-verified example"
    assert ex["pre_verified_example"] is True
    assert ex["cached"] is True
    assert ex["result"]["pre_verified_example"] is True

