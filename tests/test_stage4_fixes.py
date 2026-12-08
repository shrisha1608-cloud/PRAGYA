"""Unit and API tests for Stage 4 small fixes (4a-4f)."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend import auth as auth_mod
from backend import main as main_mod
from rag.language_utils import detect_language
from rag.pdf_chunker import join_lines


def test_4a_document_page_matches_multipage_array(tmp_path: Path):
    meta_file = tmp_path / "metadata_pdf.json"
    meta_file.write_text(
        json.dumps([
            {"source": "nta.pdf", "page": 70, "pages": [70, 71], "chunk_id": 156, "section": "S", "text": "Spans 70 and 71."},
        ]),
        encoding="utf-8",
    )
    client = TestClient(main_mod.app)
    with patch("rag.pdf_vector_store._resolve_active_files", return_value=(tmp_path / "idx.faiss", meta_file)):
        r71 = client.get("/documents/nta.pdf/page/71")
        assert r71.status_code == 200
        assert r71.json()["chunk_count"] == 1
        assert r71.json()["chunks"][0]["chunk_id"] == 156


def test_4b_search_rejects_query_exceeding_1000_chars():
    client = TestClient(main_mod.app)
    res = client.get("/search", params={"q": "a" * 1001})
    assert res.status_code == 422


def test_4c_language_detection_stray_indic_short_hindi_and_codemixed():
    # R6 input: stray Hindi word in English query must stay 'en'
    r6 = detect_language("What does the NITI Aayog report say about शिक्षा in India?")
    assert r6["language"] == "en"
    assert r6["non_latin_ratio"] < 0.20

    # Short Hindi query must detect 'hi'
    short_hi = detect_language("शिक्षा नीति?")
    assert short_hi["language"] == "hi"

    # Code-mixed query with >=20% Devanagari detects 'hi' and is_code_mixed=True
    mixed = detect_language("NEP 2020 और NTA exam की तुलना करें")
    assert mixed["language"] == "hi"
    assert mixed["is_code_mixed"] is True


def test_4d_render_yaml_and_dockerfile_hardening():
    render_txt = Path("render.yaml").read_text(encoding="utf-8")
    assert "OLLAMA_HOST" in render_txt
    assert "PRAGYA_OLLAMA_HOST" not in render_txt

    docker_txt = Path("Dockerfile").read_text(encoding="utf-8")
    assert "USER pragya" in docker_txt


def test_4e_production_registration_and_bootstrap_admin_only(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(auth_mod, "AUTH_USERS_FILE", tmp_path / "users.json")
    monkeypatch.setenv("PRAGYA_ENV", "production")
    monkeypatch.delenv("PRAGYA_ALLOW_REGISTRATION", raising=False)
    monkeypatch.setenv("PRAGYA_BOOTSTRAP_ADMIN_EMAIL", "boss@gov.in")

    client = TestClient(main_mod.app)
    # Open registration blocked in production by default -> 403
    r_closed = client.post("/auth/register", json={"email": "random@example.com", "password": "Password!123", "name": "R", "role": "admin"})
    assert r_closed.status_code == 403

    # Even when registration is explicitly enabled, random first user does NOT become admin
    monkeypatch.setenv("PRAGYA_ALLOW_REGISTRATION", "true")
    r_user = client.post("/auth/register", json={"email": "random@example.com", "password": "Password!123", "name": "R", "role": "admin"})
    assert r_user.status_code == 201
    assert r_user.json()["user"]["role"] == "user"

    # Configured bootstrap admin email DOES get admin
    r_boss = client.post("/auth/register", json={"email": "boss@gov.in", "password": "Password!123", "name": "Boss", "role": "admin"})
    assert r_boss.status_code == 201
    assert r_boss.json()["user"]["role"] == "admin"


def test_4e_proxy_aware_rate_limit_ignores_spoofed_xff(monkeypatch):
    monkeypatch.setattr(main_mod, "RATE_LIMIT_REQUESTS", 2)
    monkeypatch.setattr(main_mod, "TRUSTED_PROXY_HOPS", 0)
    with main_mod._RATE_LOCK:
        main_mod._RATE_BUCKETS.clear()

    client = TestClient(main_mod.app)
    # With TRUSTED_PROXY_HOPS=0, rotating spoofed X-Forwarded-For headers must NOT bypass rate limit
    assert client.get("/documents", headers={"X-Forwarded-For": "1.1.1.1"}).status_code == 200
    assert client.get("/documents", headers={"X-Forwarded-For": "2.2.2.2"}).status_code == 200
    assert client.get("/documents", headers={"X-Forwarded-For": "3.3.3.3"}).status_code == 429

    # With TRUSTED_PROXY_HOPS=1, rightmost hop is trusted (attacker prefix ignored)
    monkeypatch.setattr(main_mod, "TRUSTED_PROXY_HOPS", 1)
    with main_mod._RATE_LOCK:
        main_mod._RATE_BUCKETS.clear()
    assert client.get("/documents", headers={"X-Forwarded-For": "9.9.9.9, 10.0.0.5"}).status_code == 200
    assert client.get("/documents", headers={"X-Forwarded-For": "8.8.8.8, 10.0.0.5"}).status_code == 200
    assert client.get("/documents", headers={"X-Forwarded-For": "7.7.7.7, 10.0.0.5"}).status_code == 429


def test_4f_pdf_chunker_preserves_digit_ranges_and_fixes_lowercase_hyphens():
    assert join_lines(["UDISE+ 2024-", "25 report"]) == "UDISE+ 2024-25 report"
    assert join_lines(["edu-", "cation reform"]) == "education reform"
