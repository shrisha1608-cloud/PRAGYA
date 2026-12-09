"""Tests for Stage 9 deployment preparation: seed bootstrap, render/Dockerfile, SameSite=Lax, embedding compat."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import faiss
import numpy as np
import pytest


def test_seed_bootstrap_copies_active_generation_with_sha256(tmp_path: Path):
    from backend.seed_bootstrap import ensure_seeded_data_dir

    seed_dir = tmp_path / "seed"
    data_dir = tmp_path / "data"
    gen4 = seed_dir / "index" / "generations" / "gen_4"
    gen4.mkdir(parents=True)
    (seed_dir / "state").mkdir(parents=True)

    idx = faiss.IndexFlatIP(4)
    idx.add(np.eye(4, dtype=np.float32)[:2])
    faiss.write_index(idx, str(gen4 / "pragya_pdf.faiss"))
    (gen4 / "metadata_pdf.json").write_text(json.dumps([{"text": "a"}, {"text": "b"}]), encoding="utf-8")
    (seed_dir / "index" / "index_manifest.json").write_text(
        json.dumps({"version": 2, "generation": 4, "next_vector_id": 2, "documents": {}}),
        encoding="utf-8",
    )
    (seed_dir / "state" / "document_registry.json").write_text('{"a.pdf":{"is_demo":false}}', encoding="utf-8")

    report = ensure_seeded_data_dir(seed_dir=seed_dir, data_dir=data_dir)
    assert report["seeded"] is True
    assert report["generation"] == 4
    assert report["verified_files"] >= 3
    assert (data_dir / "index" / "generations" / "gen_4" / "pragya_pdf.faiss").exists()
    assert (data_dir / "state" / "document_registry.json").exists()

    # Second boot must NOT overwrite existing data_dir
    report2 = ensure_seeded_data_dir(seed_dir=seed_dir, data_dir=data_dir)
    assert report2["seeded"] is False


def test_render_yaml_and_dockerfile_deployment_hardening():
    render_txt = Path("render.yaml").read_text(encoding="utf-8")
    assert "disk:" in render_txt
    assert "mountPath:" in render_txt
    assert "PRAGYA_DATA_DIR" in render_txt
    assert "PRAGYA_TRUSTED_PROXY_HOPS" in render_txt
    assert "OLLAMA_HOST" in render_txt

    docker_txt = Path("Dockerfile").read_text(encoding="utf-8")
    assert "PRAGYA_SEED_DIR" in docker_txt
    assert "--workers" in docker_txt
    assert "USER pragya" in docker_txt
    assert "HEALTHCHECK" in docker_txt


def test_session_cookie_stays_samesite_lax():
    main_txt = Path("backend/main.py").read_text(encoding="utf-8")
    assert 'samesite="lax"' in main_txt
    assert 'samesite="none"' not in main_txt.lower()


def test_check_embedding_compat_tool_passes_and_fails(tmp_path: Path):
    from tools.check_embedding_compat import run_compat_check

    idx_dir = tmp_path / "index"
    gen4 = idx_dir / "generations" / "gen_4"
    gen4.mkdir(parents=True)

    vecs = np.eye(8, dtype=np.float32)[:5]
    idx = faiss.IndexFlatIP(8)
    idx.add(vecs)
    faiss.write_index(idx, str(gen4 / "pragya_pdf.faiss"))
    meta = [{"vector_id": i, "source": "a.pdf", "text": f"chunk text {i}"} for i in range(5)]
    (gen4 / "metadata_pdf.json").write_text(json.dumps(meta), encoding="utf-8")
    (idx_dir / "index_manifest.json").write_text(
        json.dumps({"version": 2, "generation": 4, "next_vector_id": 5, "documents": {}}),
        encoding="utf-8",
    )

    # Matching embeddings -> pass (min cosine == 1.0 >= 0.99)
    res_ok = run_compat_check(index_dir=idx_dir, sample_size=5, embed_fn=lambda texts: vecs.copy())
    assert res_ok["passed"] is True
    assert res_ok["min_cosine"] >= 0.99

    # Orthogonal embeddings -> fail (min cosine == 0.0 < 0.99)
    bad_vecs = np.roll(vecs, 1, axis=1)
    res_bad = run_compat_check(index_dir=idx_dir, sample_size=5, embed_fn=lambda texts: bad_vecs.copy())
    assert res_bad["passed"] is False
    assert res_bad["min_cosine"] < 0.99
