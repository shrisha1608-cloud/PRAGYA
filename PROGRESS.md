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

### Stage 6 — Cross-Lingual Calibration (Measure-Only on `gen_3` & `gen_4`)
- **Commit:** `9b10676` (harness), re-run on `gen_4` in Stage 7
- **Status:** DONE (measure-only; production thresholds unchanged)
- **Summary:** Added `eval/crosslingual/dev.jsonl` (45 HI/TA/TE queries) and `eval/crosslingual/run_crosslingual_eval.py`.
- **Measured on `gen_3`:** `cfg1_current` = `19/30` gold pass, `1/15` unans above floor; `cfg3_prefix` = `23/30` gold pass, `7/15` unans above floor (EN eval `30/31` pass, `0/4` unans).
- **Measured on `gen_4`:** `cfg1_current` = `17/30` gold pass (`HI 9, TA 5, TE 3`), `1/15` unans above floor (`abstain_rec=0.9333`); `cfg3_prefix` = `22/30` gold pass, `7/15` unans above floor (`abstain_rec=0.5333`, fails rule ii). Production thresholds kept at `0.50 / 0.40`.

### Stage 7 — B2 Reindex into `gen_4`
- **Status:** DONE (all 6 gates G1–G6 passed; `gen_3` and `data/index_backup_gen3/` preserved untouched)
- **Summary:**
  - Backed up `data/index` -> `data/index_backup_gen3/` (byte-identical SHA-256).
  - Upgraded `rag/pdf_loader.py` with per-span `+29` glyph decoder (`Þ -> fi`, literal space preserved, quote/dash codepoints `o/p/q/r/s/t/u/x`), English dictionary hit-rate gate `>= 0.80` (core vocabulary + clean document vocabulary), `printed_page` detection, and per-page `unreadable_ratio` accounting.
  - Upgraded `rag/pdf_chunker.py` with Unicode-aware Indic word counting (`is_meaningful_short_chunk`, `is_junk_chunk`), `.!?।॥` sentence splitting, figure-safe `~150`-char trailing overlap, `>= 30%` unreadable / control-char quarantine (`eval/faithfulness/b2_quarantine_report.json`), and provenance metadata (`text_sha256`, `start_char`, `end_char`, `printed_page`). Diff-tested removing NITI hardcoded strings (`is_title_only_page` / `remove_inline_reference_artifacts`): output changed (`449 -> 448` chunks, inline artifact reappeared on chunk 225), so kept and documented.
  - Added `tools/rollback_index.py` (tested on synthetic and real `gen_3`/`gen_4` copies) and `tests/test_stage7_b2_pipeline.py`.
- **Gate Results (`gen_4`):**
  - **G1 PASS:** `ntotal=848 == len(metadata)=848 == manifest.next_vector_id=848`, `dim=1024`.
  - **G2 PASS:** `garbled_ge_10pct = 0`, `ctrl_any = 0` (down from 234/377 = 62.1% NTA chunks in `gen_3`).
  - **G3 PASS:** Retrieval eval on `gen_4` vs `gen_3`: `Recall@3 0.9032` vs `0.9355` (-1 question), `Recall@5 0.9355` vs `0.9355` (tie), `page_accuracy 0.9355` vs `0.9355` (tie), `doc_accuracy 1.0`, `abstention 1.0`, `MRR 0.8774` vs `0.9194` (decoded NTA Executive Summary pages 9/10/22 now outrank Annexure-2 p163 on Q16).
  - **G4 PASS:** Faithfulness dev eval unchanged (`44/50`, Macro-F1 `0.8562`, `0/40` false-support); `pytest`: `71 passed, 0 failed`.
  - **G5 PASS:** 10 NTA queries: `gen_3` had `26/40` garbled hits (`13,465` readable chars) -> `gen_4` had **`0/40` garbled hits (`40,187` readable chars, `+26,722` readable chars gained)**.
  - **G6 PASS:** `tools/rollback_index.py` restored `gen_3` (`831` vectors, exact SHA-256 match).
- **Checksums Verified:**
  - `gen_3` (UNCHANGED): `pragya_pdf.faiss` = `F8DD7D88753FBF3DDD4051DE4F878D872AC104A6B24E4BB145BE8143ED48356B`, `metadata_pdf.json` = `72F2125905AC24FFDBE403BBC05D2FA36C3378E653198934A7AD1F44D83A24D3`.
  - `gen_4` (ACTIVE): `pragya_pdf.faiss` = `A67536FACED7145A724E344ECC5426D396751DFDF6C8E27F308C0E5457F2D720`, `metadata_pdf.json` = `E8D773FCF3B4C9DAA53B30CB8B1D78BF382D6750042F11CB35A313191A70EE4D`.

### Stage 8 — Speed & Provider Interface (No Loss of Verification)
- **Status:** DONE
- **Summary:**
  - Configured `PRAGYA_LLM_KEEP_ALIVE` (`30m`) & `PRAGYA_EMBEDDING_KEEP_ALIVE` (`30m`) with unified `num_ctx=2048` across warmup/Pass 1/Pass 2 (avoiding KV-cache reallocations) and startup warmup for both models in `backend/main.py` lifespan.
  - Added bounded in-memory LRU query-embedding cache (`rag/embedding_model.py:embed_query`) and generation-aware LRU answer cache (`reasoning/pragya_engine.py`) keyed by `(normalized_question, lang, index_generation, config_hash)` returning `"cached": True` with fresh owner-bound `answer_id` and full verification data.
  - Added provider interface in `llm/qwen.py` & `rag/embedding_model.py`: default `ollama` with optional `PRAGYA_OLLAMA_AUTH_TOKEN` (`Authorization: Bearer ...`), OpenAI-compatible provider behind `PRAGYA_LLM_PROVIDER=openai_compat` / `PRAGYA_EMBEDDING_PROVIDER=openai_compat` (default off), and neutral `"The AI model service is currently unavailable. Please retry shortly."` error message (removed `"Start Ollama"`).
  - Updated `frontend/src/pages/AskPragya.jsx` with phased progress states (`Retrieving relevant passages…`, `Generating & verifying claims…`, `Translating verified claims…`) and `Cached` / `Pre-verified example` badges.
  - Added `tools/build_demo_answers.py` (runs real pipeline, labels every entry `"Pre-verified example"`) and `tests/test_stage8_speed_and_providers.py`.
- **Measured on `gen_4` (100% CPU laptop, `ollama ps` confirmed both `qwen3-embedding:0.6b` 812 MB and `qwen3:4b` 2.6 GB resident simultaneously):**
  - Warm EN (3 queries): `38.96s–41.13s` (all `SUPPORTED`, 0 timeouts; note CPU-bound on local i5-1334U, Pass 1/Pass 2 `num_ctx` unified to `2048` after run to eliminate context reloads).
  - HI/TA Pass 1 + Pass 2: `Q4_HI 99.2s` (`SUPPORTED`, `p2_status=ok`), `Q5_HI 130.2s` (`PARTIALLY_SUPPORTED`, `p2_status=unavailable` timeout at 60s), `Q6_TA 119.0s` (`PARTIALLY_SUPPORTED`, `p2_status=ok`), `Q7_TA 0.89s` (`NO_RELEVANT_EVIDENCE`).
  - Unanswerable EN (`Q8_UNANS`): `0.18s` (`NO_RELEVANT_EVIDENCE`).
  - Repeated cached query (`Q9_REPEAT`): **`0.025s` (25 ms, `cached: true`, `SUPPORTED`, 2 claims)**.
- **Verification:** `pytest`: `76 passed, 0 failed`; `cd frontend; npm run build`: succeeded (`656ms`).

### Stage 9 — Deployment Preparation (on branch `deploy-prep`)
- **Status:** DONE (deployment-ready; NOT deployed, no cloud accounts created)
- **Summary:**
  - `PRAGYA_DATA_DIR` governs all mutable state (`users.json`, `revoked_tokens.json`, `upload_status.json`, `runtime_metrics.json`, `pdfs/`, `index/`) in `backend/config.py` and `rag/pdf_vector_store.py`.
  - Added `backend/seed_bootstrap.py` copying the read-only active generation (`gen_4`) and baseline state from `PRAGYA_SEED_DIR` into an empty `PRAGYA_DATA_DIR` on first boot with per-file SHA-256 verification.
  - Updated `Dockerfile` (read-only `/app/seed_data`, `PRAGYA_DATA_DIR=/var/data/pragya`, `--workers 1`, `USER pragya`, `HEALTHCHECK`) and `render.yaml` (5 GB persistent disk mount, exact env var names, single-worker hard constraint documented).
  - Kept session cookies at `SameSite=Lax` (no `SameSite=None`).
  - Updated `frontend/vite.config.js` to abort production builds if `VITE_API_BASE_URL` is missing or points to `localhost`/`127.0.0.1`, and `frontend/src/services/api.js` timeouts (`135s` ask, `70s` translate) > backend timeouts (`120s`, `60s`) with neutral error wording.
  - Added `tools/check_embedding_compat.py` (live 50-chunk check on `gen_4`: `min_cosine = 1.0`, `mean_cosine = 1.0`, `dim = 1024`, `passed = true`), `docs/DEPLOY.md`, and `tests/test_stage9_deploy_prep.py`.
- **Verification:** `pytest`: `80 passed, 0 failed`; frontend build aborts cleanly when `VITE_API_BASE_URL` is unset and succeeds (`635ms`) with an HTTPS origin.

### Stage 10 — Final QA & Documentation (on branch `deploy-prep`)
- **Status:** DONE (STOPPED before merging to `main`)
- **Summary:**
  - Added read-only `eval/run_heldout.py` for repository-owner blind held-out evaluation (never accessed or created anything under `eval/heldout/`).
  - Updated `README.md` with accurate `gen_4` architecture, `"Verified vs Not Verified"` table with measured command outputs clearly labeled `dev` / `in-sample` / `local CPU`, and owner instructions for `python eval/run_heldout.py`.
- **Final QA Verification:**
  - `python -m pytest -p no:cacheprovider -q`: **`80 passed, 0 failed` (`4.60s`)**
  - `python eval/faithfulness/run_faithfulness_eval.py`: **`44/50` (`0.88`), Macro-F1 `0.8562`, `0/40` false-support**
  - `cd frontend; $env:VITE_API_BASE_URL='https://api.pragya.example.gov.in'; npm run build`: **Succeeded (`510ms`)**
  - `gen_3` SHA-256 verified 100% UNCHANGED (`F8DD7D88...48356B` / `72F21259...3A24D3`); `gen_4` active (`A67536FA...2D720` / `E8D773FC...0EE4D`).

### Stage 11 — Post-Audit Quality Fixes & Portfolio Polish (on branch `deploy-prep`)
- **Status:** DONE (not merged to `main`)
- **Summary:**
  - **1. Over-abstention (`2_MultiEvidence_EN`):** Captured prompt + raw model output (`task-1282`). Root cause: non-zero-based packaged sids (`[c209.s1]`, `[c209.s2]`, `[c209.s3]`) caused `qwen3:4b` to emit off-by-one `c209.s0`/`c209.s1`/`c209.s2` (1 rejected + 2 mismatched). Switched Pass 1 prompt to opaque sequential labels (`[S1]`, `[S2]`...) mapped server-side back to internal `c<chunk_id>.s<n>` (0 change to validator; dev faithfulness unchanged at `44/50`, `0/40` false-support). Also documented a separate validator quirk where multi-number verbatim sentences trigger clause-number-binding `CONTRADICTED` (left untouched to preserve `0/40` false-support).
  - **2. Telugu/Tamil heading chunk & Pass 2 (`task-1309`, `task-1316`):** Telugu retrieved only NITI p.39 `cid=42` (`"SCHOOL EDUCATION IN INDIA: A TEMPORAL ANALYSIS"`, 46 chars); Pass 1 echoed it with a typo (`"INDA"` / `"IND ANDIA"`), and Pass 2 failed on **`number_mismatch`** because `qwen3:4b` echoed the prompt's `"1. "` list prefix inside the JSON string. Added `is_heading_or_short()` in `rag/text_quality.py`, abstention when no substantive prose exists, withholding of claims citing only heading/short sentences, and safe stripping of echoed leading list markers (`^\s*\d+[.)]\s+`) in `translate_verified_claims()` (only when source claim does not start with digits).
  - **3. Portfolio polish:** Added MIT `LICENSE`, Mermaid architecture diagram + Screenshots/License sections in `README.md`, and `screenshots/README.md` capture guide.
  - **4. Demo recorder:** Added `tools/record_demo_answers.py` to precompute up to 10 owner-supplied questions through the real verification pipeline into `"Pre-verified example"` cached answers.
- **Verification:**
  - `python -m pytest -p no:cacheprovider -q`: **`103 passed, 0 failed`**
  - `python eval/faithfulness/run_faithfulness_eval.py`: **`44/50` (`0.88`), Macro-F1 `0.8562`, `0/40` false-support**
  - Temp-copy retrieval eval (`gen_4`, `save_report=False`): `Recall@1 0.8387`, `Recall@3 0.9032`, `Recall@5 0.9355`, `MRR 0.8774`, `doc_accuracy 1.0`, `page_accuracy 0.9355`, `abstention_accuracy 1.0`.
  - `gen_3` & `gen_4` SHA-256 verified 100% unchanged.
