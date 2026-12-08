# PRAGYA Development Progress (`trust-b1` -> `deploy-prep`)

> Maintained after each stage with commit hash, pytest counts, command summaries, and status.
> Baseline commit on `main`: `4765711`.

---

## Baseline `gen_3` Index Checksums (Immutable Reference)

- `data/index/index_manifest.json`: `2D334CF8E7BFABA67E7484F60A6DE704BFE4885AF160F5F26DE6996D2C33D4F1`
- `data/index/generations/gen_3/pragya_pdf.faiss`: `F8DD7D88753FBF3DDD4051DE4F878D872AC104A6B24E4BB145BE8143ED48356B`
- `data/index/generations/gen_3/metadata_pdf.json`: `72F2125905AC24FFDBE403BBC05D2FA36C3378E653198934A7AD1F44D83A24D3`

---

## Completed Stages (on `trust-b1`)

### Stage 1 — Measurement Harness & NTA Garble Census
- **Commit:** `71ce6e1`
- **Status:** DONE
- **Summary:** Added `eval/faithfulness/` (`dev.jsonl` 50 pairs, `run_faithfulness_eval.py`, `baseline_before.json`, `nta_census.json`, `README.md`) and `eval/heldout/README.md`.
- **Measured NTA C1 Census (`gen_3`, 377 NTA chunks):** 234/377 (62.1%) >=10% garbled, 185/377 (49.1%) >=30% garbled, 108/377 (28.6%) >=50% garbled.

### Stage 2 & Stage 2.6 — Evidence Validator Hardening
- **Commits:** `d75c0c9` (Stage 2), `a003917` (Stage 2.6e)
- **Status:** DONE
- **Summary:** Implemented validator fixes 2a–2f (relevance floor, clause number binding, quantifiers, embedding cap, TA/TE suffix negation, Qwen JSON parser) plus conservative spelled-out English number words.
- **Measured Faithfulness Dev Eval:** `44/50` correct, Macro-F1 `0.8562`, `0/40` false-support.

### Stage 3 — Claim-First Sentence-Cited Engine & Pass 2 Translation
- **Commit:** `3dc0495`
- **Status:** DONE
- **Summary:** Added `rag/text_quality.py` (C1 garble guard + smart sentence splitter), claim-first sentence-cited `reasoning/pragya_engine.py` (`num_predict=300`, `num_ctx=2048`), Pass 2 `POST /translate-claims`, HTTP 200 `GENERATION_UNAVAILABLE` graceful degradation, minimal `AskPragya.jsx` UI, and `tests/test_stage3_claim_first.py`.
- **Measured 9-Query Latency (`gen_3`):** Warm EN `26.0s–31.4s` (0 timeouts), HI/TA Pass 1 + Pass 2 `37.3s–40.1s` (`p2_status="ok"`).

### Stage 3.1 — Checks & Small Fixes
- **Commit:** `a1be6f7`
- **Status:** DONE
- **Summary:** Owner-bound `answer_id` (`secrets.token_urlsafe(24)`, 404 cross-user), translation negation/quantifier guard + `"Machine translation of the verified English claim"` UI label, `metrics_store.py` counting `GENERATION_UNAVAILABLE` as failure, `_abstention_response` returning `retrieval_status`.
- **Measured Packaging Recall:** `29/31` (`93.5%`, above 85% threshold; min=2, median=8, max=11 sentences/prompt).

### Stage 4 — Security & Small Fixes (4a–4f + Delta)
- **Commits:** `1490986` (initial 4a–4f), plus Stage 4 delta commit (next)
- **Status:** DONE
- **Summary:**
  - `1490986`: Multipage inspector (`4a`), `/search` `max_length=1000` (`4b`), `non_latin_ratio >= 0.20` (`4c`), `render.yaml` `OLLAMA_HOST` & `Dockerfile` `USER pragya` (`4d`), prod registration block + bootstrap-admin-only + proxy-aware XFF rate limiting (`4e`), lowercase-only hyphen repair + digit range preservation (`4f`).
  - Delta: `Dockerfile` `HEALTHCHECK` probing `/health`; `backend/config.py:validate_startup_config()` refusing `localhost`/`127.0.0.1` CORS in production; `backend/auth.py` atomic persistence of revoked JTIs (`revoked_tokens.json`) surviving restarts; `backend/upload_store.py:validate_pdf_bytes()` rejecting encrypted PDFs and PDFs > 1000 pages.
- **Pytest:** `66 passed, 0 failed` (`python -m pytest -p no:cacheprovider -q`).

### Stage 5 — Document Registry & Demo Filter
- **Commit:** `e547fe4` (+ `9b10676` tracking `data/state/document_registry.json`)
- **Status:** DONE
- **Summary:** Added `data/state/document_registry.json`, `backend/document_registry.py`, `PRAGYA_INCLUDE_DEMO_DOCS` (default `False` in prod), demo chunk filtering before sentence packaging, `"Demo document"` UI badge, and `tests/test_stage5_registry.py`.

### Stage 6 — Cross-Lingual Calibration (Measure-Only on `gen_3`)
- **Commit:** `9b10676`
- **Status:** MEASURED ON `gen_3` (to be re-run on `gen_4` after Stage 7)
- **Summary:** Added `eval/crosslingual/dev.jsonl` (45 HI/TA/TE queries) and `eval/crosslingual/run_crosslingual_eval.py`.
- **Measured on `gen_3`:** `cfg1_current` = `19/30` gold pass, `1/15` unans above floor; `cfg3_prefix` = `23/30` gold pass, `7/15` unans above floor (EN eval `30/31` pass, `0/4` unans). No production settings changed.
- **Pytest at `9b10676`:** `63 passed, 0 failed`.
