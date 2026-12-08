"""End-to-end FastAPI tests for auth, upload security, missing index, and full RAG workflow."""

import json
from pathlib import Path

import numpy as np
import pymupdf
import pytest
from fastapi.testclient import TestClient

import backend.auth as auth_mod
import backend.main as main_mod
import backend.upload_store as upload_store
import rag.pdf_retriever as retriever
import rag.pdf_vector_store as store
import reasoning.pragya_engine as engine
from llm.qwen import UpstreamLLMError


def _make_valid_pdf_bytes(text: str) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_textbox(pymupdf.Rect(72, 72, 540, 720), text)
    data = doc.tobytes()
    doc.close()
    return data


def _mock_embed(texts, **_kwargs):
    dim = 16
    vecs = np.zeros((len(texts), dim), dtype="float32")
    for i, text in enumerate(texts):
        t = text.lower()
        if any(w in t for w in ("bus", "transport", "attendance", "school", "rural")):
            vecs[i, 0] = 1.0
        else:
            vecs[i, 8] = 1.0
    norms = np.linalg.norm(vecs, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return vecs / norms


@pytest.fixture()
def api_client(tmp_path, monkeypatch):
    upload_dir = tmp_path / "pdfs"
    index_dir = tmp_path / "index"
    state_dir = tmp_path / "state"
    upload_dir.mkdir()
    state_dir.mkdir()

    monkeypatch.setattr(main_mod, "UPLOAD_DIR", upload_dir)
    monkeypatch.setattr(main_mod, "INDEX_DIR", index_dir)
    monkeypatch.setattr(auth_mod, "AUTH_USERS_FILE", state_dir / "users.json")
    monkeypatch.setattr(upload_store, "UPLOAD_STATE_FILE", state_dir / "upload_status.json")

    monkeypatch.setattr(store, "PDF_DIR", upload_dir)
    monkeypatch.setattr(store, "INDEX_DIR", index_dir)
    monkeypatch.setattr(store, "INDEX_PATH", index_dir / "pragya_pdf.faiss")
    monkeypatch.setattr(store, "METADATA_PATH", index_dir / "metadata_pdf.json")
    monkeypatch.setattr(store, "MANIFEST_PATH", index_dir / "index_manifest.json")
    monkeypatch.setattr(store, "EXPECTED_DIMENSION", 16)
    monkeypatch.setattr(store, "load_model", lambda verbose=False: True)
    monkeypatch.setattr(store, "embed_texts", _mock_embed)
    import rag.embedding_model as em_mod
    monkeypatch.setattr(em_mod, "load_model", lambda verbose=False: True)

    monkeypatch.setattr(retriever, "INDEX_PATH", index_dir / "pragya_pdf.faiss")
    monkeypatch.setattr(retriever, "METADATA_PATH", index_dir / "metadata_pdf.json")
    monkeypatch.setattr(retriever, "MANIFEST_PATH", index_dir / "index_manifest.json")
    monkeypatch.setattr(retriever, "shared_embed_text", lambda text: _mock_embed([text])[0])
    retriever.clear_index_cache()

    with main_mod._RATE_LOCK:
        main_mod._RATE_BUCKETS.clear()

    with TestClient(main_mod.app) as client:
        yield client


def _register_and_login(client: TestClient, email: str, password: str, role: str = "user") -> dict:
    res = client.post(
        "/auth/register",
        json={"email": email, "password": password, "name": email.split("@")[0], "role": role},
    )
    assert res.status_code == 201, res.text
    token = res.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_auth_lifecycle_and_rbac(api_client):
    # Unauthenticated calls to protected endpoints fail with 401
    assert api_client.post("/ask", json={"question": "test"}).status_code == 401
    assert api_client.post("/validate-claim", json={"claim": "test"}).status_code == 401
    assert api_client.post("/documents/upload").status_code == 401

    # First user can register as admin
    admin_headers = _register_and_login(api_client, "admin@dept.gov.in", "StrongPass!123", role="admin")
    assert api_client.get("/auth/me", headers=admin_headers).json()["user"]["role"] == "admin"

    # Second user trying to request admin is downgraded to standard user
    user_headers = _register_and_login(api_client, "analyst@dept.gov.in", "StrongPass!456", role="admin")
    assert api_client.get("/auth/me", headers=user_headers).json()["user"]["role"] == "user"

    # Standard user cannot upload or trigger admin reindex (403)
    pdf_bytes = _make_valid_pdf_bytes("Rural bus routes affect school attendance.")
    res_forbidden = api_client.post(
        "/documents/upload",
        headers=user_headers,
        files={"file": ("test.pdf", pdf_bytes, "application/pdf")},
    )
    assert res_forbidden.status_code == 403
    assert api_client.post("/admin/reindex", headers=user_headers).status_code == 403

    # Logout revokes token immediately
    assert api_client.post("/auth/logout", headers=user_headers).status_code == 200
    assert api_client.get("/auth/me", headers=user_headers).status_code == 401

    # Invalid login rejected
    assert api_client.post("/auth/login", json={"email": "admin@dept.gov.in", "password": "wrong"}).status_code == 401


def test_missing_index_handled_gracefully(api_client):
    headers = _register_and_login(api_client, "admin@dept.gov.in", "StrongPass!123", role="admin")

    health = api_client.get("/health").json()
    assert health["runtime"]["evidence_index"] == "UNAVAILABLE"

    search = api_client.get("/search?q=transport").json()
    assert search["retrieval_status"] == "NO_INDEX"
    assert search["results"] == []

    ask = api_client.post("/ask", headers=headers, json={"question": "What about bus routes?"}).json()
    assert ask["abstained"] is True
    assert ask["retrieval_status"] == "NO_INDEX"

    claim = api_client.post("/validate-claim", headers=headers, json={"claim": "Buses are late."}).json()
    assert claim["retrieval_status"] == "NO_INDEX"
    assert claim["status"] == "UNSUPPORTED"


def test_upload_security_validation(api_client):
    admin_headers = _register_and_login(api_client, "admin@dept.gov.in", "StrongPass!123", role="admin")

    # 1. Non-PDF extension rejected
    r_ext = api_client.post(
        "/documents/upload",
        headers=admin_headers,
        files={"file": ("notes.txt", b"hello", "text/plain")},
    )
    assert r_ext.status_code == 400

    # 2. Spoofed PDF (invalid magic header / content) rejected
    r_spoof = api_client.post(
        "/documents/upload",
        headers=admin_headers,
        files={"file": ("fake.pdf", b"not actually a pdf", "application/pdf")},
    )
    assert r_spoof.status_code == 400

    # 3. Valid PDF accepted, duplicate rejected with 409, version_duplicate succeeds
    pdf_bytes = _make_valid_pdf_bytes("Rural bus routes experienced service reductions and 94% attendance.")
    r_ok = api_client.post(
        "/documents/upload",
        headers=admin_headers,
        files={"file": ("policy.pdf", pdf_bytes, "application/pdf")},
    )
    assert r_ok.status_code == 202

    r_dup = api_client.post(
        "/documents/upload",
        headers=admin_headers,
        files={"file": ("policy.pdf", pdf_bytes, "application/pdf")},
    )
    assert r_dup.status_code == 409

    r_ver = api_client.post(
        "/documents/upload?version_duplicate=true",
        headers=admin_headers,
        files={"file": ("policy.pdf", pdf_bytes, "application/pdf")},
    )
    assert r_ver.status_code == 202
    assert r_ver.json()["document"]["id"] == "policy_v2.pdf"


def test_full_rag_workflow_and_upstream_error_handling(api_client, monkeypatch):
    admin_headers = _register_and_login(api_client, "admin@dept.gov.in", "StrongPass!123", role="admin")
    pdf_bytes = _make_valid_pdf_bytes(
        "Irregular rural bus services cause students to arrive late to school. "
        "The district recorded 94% school attendance in 2019."
    )

    upload = api_client.post(
        "/documents/upload",
        headers=admin_headers,
        files={"file": ("rural_transport.pdf", pdf_bytes, "application/pdf")},
    )
    assert upload.status_code == 202

    # BackgroundTasks run synchronously in Starlette TestClient
    docs = api_client.get("/documents").json()
    assert docs["count"] >= 1
    assert any(d["id"] == "rural_transport.pdf" and d["status"] == "INDEXED" for d in docs["documents"])

    # Search finds the indexed document
    search = api_client.get("/search?q=rural+bus+attendance").json()
    assert search["retrieval_status"] == "OK"
    assert search["count"] >= 1
    chunk_id = search["results"][0]["chunk_id"]
    page = search["results"][0]["page"]

    # Mock LLM for /ask
    llm_reply = {
        "potential_issue": "Irregular rural bus services delay school commute.",
        "evidence": [
            {
                "source": "rural_transport.pdf",
                "page": page,
                "chunk_id": chunk_id,
                "quote": "Irregular rural bus services cause students to arrive late to school",
                "finding": "Irregular rural bus services cause students to arrive late to school.",
            }
        ],
        "connection": "Irregular bus services delay student arrivals despite 94% attendance.",
        "historical_signal": "NONE",
        "potential_policy_gap": "Inference: Attendance metrics may mask punctuality barriers.",
        "claims": [
            {"claim": "Irregular rural bus services cause students to arrive late to school."},
            {"claim": "The district recorded 94% school attendance in 2019."},
        ],
        "what_to_investigate_next": "Audit bus punctuality logs.",
    }
    monkeypatch.setattr(engine, "generate_response", lambda *_a, **_k: json.dumps(llm_reply))

    ask = api_client.post("/ask", headers=admin_headers, json={"question": "How do rural buses affect school attendance?"})
    assert ask.status_code == 200
    body = ask.json()
    assert body["abstained"] is False
    assert body["status"] == "SUPPORTED"
    assert body["evidence"][0]["verified"] is True

    # Irrelevant query abstains cleanly
    irrelevant_ask = api_client.post("/ask", headers=admin_headers, json={"question": "Quantum physics equations"})
    assert irrelevant_ask.status_code == 200
    assert irrelevant_ask.json()["abstained"] is True

    # Validate claim (supported vs numerical contradiction)
    vc_ok = api_client.post(
        "/validate-claim",
        headers=admin_headers,
        json={"claim": "The district recorded 94% school attendance in 2019."},
    ).json()
    assert vc_ok["status"] == "SUPPORTED"

    vc_bad = api_client.post(
        "/validate-claim",
        headers=admin_headers,
        json={"claim": "The district recorded 50% school attendance in 2019."},
    ).json()
    assert vc_bad["status"] == "CONTRADICTED"

    # Upstream LLM failure returns 502 without leaking internals
    def failing_llm(*_a, **_k):
        raise UpstreamLLMError("secret internal stack trace")

    monkeypatch.setattr(engine, "generate_response", failing_llm)
    err_res = api_client.post("/ask", headers=admin_headers, json={"question": "How do rural buses affect school attendance?"})
    assert err_res.status_code == 502
    assert "secret internal stack trace" not in err_res.text
