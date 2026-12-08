"""Tests for Stage 7 (B2) PDF decoding, Unicode-aware chunking, overlap, metadata, and rollback."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import faiss
import numpy as np
import pytest

from rag import pdf_chunker, pdf_loader, pdf_vector_store


def test_shift29_decoder_handles_nta_spans_and_rejects_gibberish():
    # Known NTA shifted spans
    dec_date, ok_date = pdf_loader.try_decode_shifted_span("2FWREHU\x03\x15\x13\x15\x17\x03")
    assert ok_date is True
    assert dec_date == "October 2024 "

    dec_fi, ok_fi = pdf_loader.try_decode_shifted_span("7KH\x03&RPPLWWHH\x03FRQÞUPHG\x03WKH\x03UHSRUW\x11")
    assert ok_fi is True
    assert dec_fi == "The Committee confirmed the report."

    # Literal space inside shifted span must stay space (not '=') and 'p' -> apostrophe
    dec_apos, ok_apos = pdf_loader.try_decode_shifted_span("7KH\x03 17$pV\x03 UHSRUW\x03 DQG\x03 SROLF\\")
    assert ok_apos is True
    assert "=" not in dec_apos
    assert "NTA's" in dec_apos

    # Pure gibberish shifted text must fail the >= 0.80 English dictionary gate
    _, ok_gib = pdf_loader.try_decode_shifted_span("]\\^_`\x03bcdef\x03ghijk\x03lmnop\x03qrstu")
    assert ok_gib is False


def test_unicode_aware_short_chunk_and_junk_detector_keep_indic():
    hindi_prose = "राष्ट्रीय शिक्षा नीति 2020 के अंतर्गत विद्यालयों में गुणवत्तापूर्ण शिक्षा सुनिश्चित की जाएगी।"
    tamil_prose = "தேசிய கல்விக் கொள்கை 2020 பள்ளிகளில் தரமான கல்வியை உறுதி செய்கிறது."

    assert pdf_chunker.is_junk_chunk(hindi_prose) is False
    assert pdf_chunker.is_junk_chunk(tamil_prose) is False
    assert pdf_chunker.is_meaningful_short_chunk(hindi_prose[:70]) is True
    assert pdf_chunker.is_meaningful_short_chunk(tamil_prose[:70]) is True


def test_danda_sentence_splitting_and_overlap():
    hindi_long = " ".join(
        [f"यह शिक्षा नीति का महत्वपूर्ण वाक्य संख्या {i} है जो छात्रों के विकास पर केंद्रित है।" for i in range(1, 30)]
    )
    pieces = pdf_chunker.split_by_sentences(hindi_long, max_chars=300, overlap_chars=150)
    assert len(pieces) >= 3
    # Adjacent pieces should overlap by ~100-180 chars (tail of piece[i] appears at start of piece[i+1])
    tail_snippet = pieces[0][-60:]
    assert tail_snippet in pieces[1]


def test_chunk_metadata_fields_and_quarantine():
    pages = [
        {
            "source": "sample.pdf",
            "page": 1,
            "printed_page": "i",
            "text": "The Ministry of Education published this policy report on school infrastructure and teacher training across rural districts in India.",
            "unreadable_ratio": 0.0,
        },
        {
            "source": "sample.pdf",
            "page": 2,
            "printed_page": "2",
            "text": "Unreadable page content with high garble ratio should be quarantined and never indexed into FAISS.",
            "unreadable_ratio": 0.45,
        },
        {
            "source": "sample.pdf",
            "page": 3,
            "printed_page": "3",
            "text": "Raw control \x03\x15\x13\x15\x17 bytes must never be indexed into the vector store.",
            "unreadable_ratio": 0.0,
        },
    ]
    quarantined = []
    chunks = pdf_chunker.create_chunks(pages, max_chars=1200, quarantined_out=quarantined)
    assert len(chunks) == 1
    c = chunks[0]
    assert c["printed_page"] == "i"
    assert isinstance(c["text_sha256"], str) and len(c["text_sha256"]) == 64
    assert isinstance(c["start_char"], int) and c["start_char"] >= 0
    assert isinstance(c["end_char"], int) and c["end_char"] > c["start_char"]
    # Page 2 (>=30% unreadable) and Page 3 (control chars) must be quarantined
    assert len(quarantined) >= 1
    for ch in chunks:
        assert not any(1 <= ord(x) <= 31 and x not in "\n\t\r" for x in ch["text"])


def test_rollback_index_script_restores_previous_generation(tmp_path: Path, monkeypatch):
    from tools import rollback_index

    idx_dir = tmp_path / "index"
    gen3 = idx_dir / "generations" / "gen_3"
    gen4 = idx_dir / "generations" / "gen_4"
    gen3.mkdir(parents=True)
    gen4.mkdir(parents=True)

    # Create gen_3 (2 vectors) and gen_4 (3 vectors)
    idx3 = faiss.IndexFlatIP(4)
    idx3.add(np.eye(4, dtype=np.float32)[:2])
    faiss.write_index(idx3, str(gen3 / "pragya_pdf.faiss"))
    meta3 = [{"vector_id": 0, "source": "a.pdf", "text": "g3-0"}, {"vector_id": 1, "source": "a.pdf", "text": "g3-1"}]
    (gen3 / "metadata_pdf.json").write_text(json.dumps(meta3), encoding="utf-8")

    idx4 = faiss.IndexFlatIP(4)
    idx4.add(np.eye(4, dtype=np.float32)[:3])
    faiss.write_index(idx4, str(gen4 / "pragya_pdf.faiss"))
    meta4 = [{"vector_id": i, "source": "a.pdf", "text": f"g4-{i}"} for i in range(3)]
    (gen4 / "metadata_pdf.json").write_text(json.dumps(meta4), encoding="utf-8")

    manifest = {
        "version": 2,
        "generation": 4,
        "embedding_model": "qwen3-embedding:0.6b",
        "dimension": 4,
        "next_vector_id": 3,
        "documents": {"a.pdf": {"chunks": 3, "start_vector_id": 0, "end_vector_id": 2}},
    }
    (idx_dir / "index_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    result = rollback_index.rollback_to_generation(index_dir=idx_dir, target_generation=3)
    assert result["generation"] == 3
    assert result["vectors"] == 2

    new_manifest = json.loads((idx_dir / "index_manifest.json").read_text(encoding="utf-8"))
    assert new_manifest["generation"] == 3
    assert new_manifest["next_vector_id"] == 2
    assert (gen4 / "pragya_pdf.faiss").exists()  # Does not destroy gen_4
