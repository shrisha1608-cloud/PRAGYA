"""Tests for Stage 8: keep_alive, provider interface, LRU caches, neutral errors, and demo answers tool."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import numpy as np
import pytest

from backend import main as main_mod
from llm import qwen as qwen_mod
from rag import embedding_model as em_mod
from reasoning import pragya_engine as eng_mod


def test_qwen_passes_keep_alive_and_optional_auth_header(monkeypatch):
    captured = {}

    class FakeClient:
        def __init__(self, **kwargs):
            captured["client_kwargs"] = kwargs

        def chat(self, **kwargs):
            captured["chat_kwargs"] = kwargs
            return {"message": {"content": '{"claims":[]}'}}

    monkeypatch.setattr(qwen_mod, "_CLIENT", None)
    monkeypatch.setattr(qwen_mod, "LLM_PROVIDER", "ollama")
    monkeypatch.setattr(qwen_mod, "LLM_KEEP_ALIVE", "30m")
    monkeypatch.setattr(qwen_mod, "OLLAMA_AUTH_TOKEN", "secret-bearer-token")
    monkeypatch.setattr(qwen_mod.ollama, "Client", FakeClient)

    out = qwen_mod.generate_response("hello", format_json=True)
    assert out == '{"claims":[]}'
    assert captured["chat_kwargs"]["keep_alive"] == "30m"
    assert captured["client_kwargs"]["headers"]["Authorization"] == "Bearer secret-bearer-token"


def test_openai_compat_provider_flag_routes_to_openai_endpoint(monkeypatch):
    monkeypatch.setattr(qwen_mod, "LLM_PROVIDER", "openai_compat")
    monkeypatch.setattr(qwen_mod, "OPENAI_BASE_URL", "https://api.example.invalid/v1")
    monkeypatch.setattr(qwen_mod, "OPENAI_API_KEY", "sk-test")

    fake_body = json.dumps({"choices": [{"message": {"content": '{"claims":[]}'}}]}).encode("utf-8")

    class FakeResp:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self): return fake_body

    seen_req = {}
    def fake_urlopen(req, timeout=None):
        seen_req["url"] = req.full_url
        seen_req["auth"] = req.get_header("Authorization")
        return FakeResp()

    with patch("urllib.request.urlopen", side_effect=fake_urlopen):
        out = qwen_mod.generate_response("test prompt", format_json=True)

    assert out == '{"claims":[]}'
    assert seen_req["url"] == "https://api.example.invalid/v1/chat/completions"
    assert seen_req["auth"] == "Bearer sk-test"


def test_neutral_error_message_has_no_start_ollama():
    msg = main_mod._public_error(qwen_mod.UpstreamLLMError("connection refused"))
    assert "Start Ollama" not in msg
    assert "unavailable" in msg.lower()


def test_query_embedding_lru_cache_avoids_duplicate_calls(monkeypatch):
    calls = {"n": 0}
    def fake_embed_request(texts):
        calls["n"] += 1
        return [np.ones(em_mod.EXPECTED_DIMENSION, dtype="float32").tolist() for _ in texts]

    monkeypatch.setattr(em_mod, "CACHE_ENABLED", False)
    monkeypatch.setattr(em_mod, "load_model", lambda verbose=False: True)
    monkeypatch.setattr(em_mod, "_embed_request", fake_embed_request)
    em_mod.clear_query_embed_cache()

    v1 = em_mod.embed_query("What is NEP 2020?")
    v2 = em_mod.embed_query("What is NEP 2020?")
    assert calls["n"] == 1
    assert np.allclose(v1, v2)


def test_generation_aware_answer_cache_hits_and_invalidates_on_generation_change(monkeypatch):
    eng_mod.clear_answer_cache()
    gen_state = {"generation": 4}
    llm_calls = {"n": 0}

    fake_diag = {
        "status": "OK",
        "results": [
            {
                "source": "School-Education-System-in-India.pdf",
                "page": 10,
                "chunk_id": 0,
                "section": "Overview",
                "text": "The Ministry of Education launched NEP 2020 to transform school education in India.",
                "semantic_score": 0.82,
                "hybrid_score": 0.78,
                "distance": 0.82,
            }
        ],
        "max_semantic_score": 0.82,
        "filtered_out_count": 0,
    }

    def fake_gen(prompt, **kwargs):
        llm_calls["n"] += 1
        return '{"claims":[{"sid":"c0.s0","claim":"The Ministry of Education launched NEP 2020 to transform school education in India."}]}'

    with patch("reasoning.pragya_engine.search_with_diagnostics", return_value=fake_diag), \
         patch("reasoning.pragya_engine.generate_response", side_effect=fake_gen), \
         patch("reasoning.pragya_engine.get_index_health", side_effect=lambda: {"generation": gen_state["generation"]}):
        r1 = eng_mod.analyze("What is NEP 2020?", language="en", user_id="alice@gov.in")
        assert r1["cached"] is False
        assert llm_calls["n"] == 1

        # Second call with normalized whitespace/casing -> cache hit (no LLM call)
        r2 = eng_mod.analyze("  what is   nep 2020? ", language="en", user_id="bob@gov.in")
        assert r2["cached"] is True
        assert llm_calls["n"] == 1
        assert r2["answer_id"] != r1["answer_id"]  # Fresh owner-bound answer_id
        assert len(r2["displayed_claims"]) == len(r1["displayed_claims"])

        # Generation bump -> cache miss
        gen_state["generation"] = 5
        r3 = eng_mod.analyze("What is NEP 2020?", language="en", user_id="alice@gov.in")
        assert r3["cached"] is False
        assert llm_calls["n"] == 2
