"""Tests for atomic FAISS persistence, crash recovery, locking, and retrieval thresholds."""

import json
import shutil
from pathlib import Path

import faiss
import numpy as np
import pytest

import rag.embedding_model as em
import rag.pdf_retriever as retriever
import rag.pdf_vector_store as store


def _deterministic_embed(texts, **_kwargs):
    """Create reproducible, topic-separated 16-d embeddings for offline tests."""
    dim = 16
    vecs = np.zeros((len(texts), dim), dtype="float32")
    for i, text in enumerate(texts):
        t = text.lower()
        if any(w in t for w in ("bus", "transport", "road", "commute")):
            vecs[i, 0] = 1.0
            vecs[i, 1] = 0.2
        elif any(w in t for w in ("school", "teacher", "education", "student")):
            vecs[i, 2] = 1.0
            vecs[i, 3] = 0.2
        elif any(w in t for w in ("mars", "astronomy", "galaxy", "rocket")):
            vecs[i, 10] = 1.0
        else:
            vecs[i, 5] = 1.0
    norms = np.linalg.norm(vecs, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return vecs / norms


@pytest.fixture()
def isolated_store(tmp_path, monkeypatch):
    pdf_dir = tmp_path / "pdfs"
    index_dir = tmp_path / "index"
    pdf_dir.mkdir()

    monkeypatch.setattr(store, "PDF_DIR", pdf_dir)
    monkeypatch.setattr(store, "INDEX_DIR", index_dir)
    monkeypatch.setattr(store, "INDEX_PATH", index_dir / "pragya_pdf.faiss")
    monkeypatch.setattr(store, "METADATA_PATH", index_dir / "metadata_pdf.json")
    monkeypatch.setattr(store, "MANIFEST_PATH", index_dir / "index_manifest.json")
    monkeypatch.setattr(store, "EXPECTED_DIMENSION", 16)
    monkeypatch.setattr(store, "load_model", lambda verbose=False: True)
    monkeypatch.setattr(store, "embed_texts", _deterministic_embed)

    monkeypatch.setattr(retriever, "INDEX_PATH", index_dir / "pragya_pdf.faiss")
    monkeypatch.setattr(retriever, "METADATA_PATH", index_dir / "metadata_pdf.json")
    monkeypatch.setattr(retriever, "MANIFEST_PATH", index_dir / "index_manifest.json")
    monkeypatch.setattr(retriever, "shared_embed_text", lambda text: _deterministic_embed([text])[0])
    retriever.clear_index_cache()

    def fake_load_pdf(path):
        return [{"source": Path(path).name, "page": 1, "text": Path(path).read_text(encoding="utf-8")}]

    def fake_chunks(pages, max_chars=1200):
        return [
            {
                "source": p["source"],
                "page": p["page"],
                "pages": [p["page"]],
                "chunk_id": idx,
                "section": "General",
                "text": p["text"],
            }
            for idx, p in enumerate(pages)
        ]

    monkeypatch.setattr(store, "load_pdf", fake_load_pdf)
    monkeypatch.setattr(store, "create_chunks", fake_chunks)

    return pdf_dir, index_dir


def test_atomic_generation_persistence_and_incremental_append(isolated_store):
    pdf_dir, index_dir = isolated_store
    (pdf_dir / "transport.pdf").write_text("Irregular rural bus transport delays commute.", encoding="utf-8")
    r1 = store.index_document("transport.pdf")
    assert r1["status"] == "INDEXED"
    assert r1["generation"] == 1
    assert r1["total_vectors"] == 1
    assert (index_dir / "generations" / "gen_1" / "pragya_pdf.faiss").exists()

    (pdf_dir / "education.pdf").write_text("Teacher training improves school education quality.", encoding="utf-8")
    r2 = store.index_document("education.pdf")
    assert r2["status"] == "INDEXED"
    assert r2["generation"] == 2
    assert r2["start_vector_id"] == 1
    assert r2["total_vectors"] == 2
    assert (index_dir / "generations" / "gen_2" / "pragya_pdf.faiss").exists()


def test_interrupted_update_preserves_previous_valid_generation(isolated_store, monkeypatch):
    pdf_dir, index_dir = isolated_store
    (pdf_dir / "transport.pdf").write_text("Irregular rural bus transport delays commute.", encoding="utf-8")
    r1 = store.index_document("transport.pdf")
    assert r1["generation"] == 1

    # Simulate a crash during _commit_generation before manifest swap
    real_replace = store.os.replace

    def crashing_replace(src, dst):
        if Path(dst).name == "index_manifest.json":
            raise OSError("Simulated power loss during manifest swap")
        return real_replace(src, dst)

    (pdf_dir / "broken.pdf").write_text("School teacher allocation report.", encoding="utf-8")
    monkeypatch.setattr(store.os, "replace", crashing_replace)

    with pytest.raises(OSError, match="Simulated power loss"):
        store.index_document("broken.pdf")

    # Restore os.replace and verify generation 1 is completely intact
    monkeypatch.setattr(store.os, "replace", real_replace)
    idx, meta = store.load_existing_index()
    assert idx.ntotal == 1
    assert len(meta) == 1
    assert meta[0]["source"] == "transport.pdf"


def test_retriever_relevance_thresholds_filter_irrelevant_queries(isolated_store):
    pdf_dir, _ = isolated_store
    (pdf_dir / "transport.pdf").write_text("Irregular rural bus transport delays commute.", encoding="utf-8")
    store.index_document("transport.pdf")

    relevant = retriever.search_with_diagnostics(
        "rural bus transport",
        min_semantic_score=0.5,
        min_hybrid_score=0.4,
    )
    assert relevant["status"] == "OK"
    assert len(relevant["results"]) == 1

    irrelevant = retriever.search_with_diagnostics(
        "mars galaxy rocket astronomy",
        min_semantic_score=0.5,
        min_hybrid_score=0.4,
    )
    assert irrelevant["status"] == "NO_RELEVANT_EVIDENCE"
    assert irrelevant["results"] == []
    assert irrelevant["filtered_out_count"] == 1


def test_missing_index_returns_no_index_status(isolated_store):
    diag = retriever.search_with_diagnostics("rural bus transport")
    assert diag["status"] == "NO_INDEX"
    assert diag["results"] == []
