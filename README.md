# PRAGYA — Evidence-Grounded Indian Public Policy Intelligence Platform

**PRAGYA** is an offline-first, evidence-grounded Retrieval-Augmented Generation (RAG) platform for querying and verifying Indian government reports, committee recommendations, and public policy documents.

---

## 1. Architecture Overview

```mermaid
flowchart LR
    UI["React + Vite Frontend\n(EN / HI / TA / TE)"] -->|HTTPS + HttpOnly Cookie| API["FastAPI Backend\n(Auth, RBAC, Rate Limit, Seed)"]
    API --> RET["Hybrid Retriever\n(FAISS IndexFlatIP + Lexical)"]
    RET --> IDX["Atomic FAISS Generations\n(gen_4: 848x1024-d, gen_3 rollback)"]
    API --> ENG["Claim-First Engine\n(Pass 1 Opaque Labels + Pass 2 MT)"]
    ENG --> TQ["Text-Quality Guard\n(Garble + Heading/Short Filter)"]
    ENG --> VAL["Server Evidence Validator\n(4-State: SUPPORTED / PARTIAL / CONTRADICTED / UNSUPPORTED)"]
    ENG --> LLM["Model Service\n(Ollama qwen3:4b + qwen3-embedding:0.6b)"]
    RET --> LLM
```

- **Frontend (`frontend/`):** React + Vite institutional web interface (`EN / HI / TA / TE`), clickable Source Page Inspector Modal (`GET /documents/{source}/page/{page}`), phased request progress indicators, explicit `"Machine translation of the verified English claim"` banners, and `"Demo document"` / `"Cached"` badges.
- **Backend (`backend/main.py`):** FastAPI service with `scrypt` password hashing, HS256 JWT `HttpOnly; SameSite=Lax` cookies, persisted token revocation (`revoked_tokens.json`), proxy-aware rate limiting (`PRAGYA_TRUSTED_PROXY_HOPS`), hardened PDF uploads (size, magic header, encryption rejection, `<=1000` page cap), and `PRAGYA_DATA_DIR` + SHA-256 first-boot seed support (`backend/seed_bootstrap.py`).
- **Retrieval & Indexing (`rag/`):**
  - `rag/pdf_loader.py`: Per-span `+29` shifted-font decoder (for affected CID/ArialNova PDFs such as the NTA Committee Report) gated by an English dictionary hit-rate `>= 0.80`, printed-page detection, and per-page unreadable-ratio accounting.
  - `rag/pdf_chunker.py`: Paragraph-aware chunker with Unicode-aware Indic word counting, `.!?।॥` sentence splitting, figure-safe `~150`-char overlap, control-char / `>=30%` unreadable quarantine, and provenance metadata (`text_sha256`, `start_char`, `end_char`, `printed_page`).
  - `rag/pdf_vector_store.py`: Atomic generation-based FAISS (`IndexFlatIP`, `1024`-d L2-normalized `qwen3-embedding:0.6b`) + JSON metadata + manifest pointer swap, with safe rollback (`tools/rollback_index.py`).
  - `rag/pdf_retriever.py`: Hybrid semantic + lexical retrieval with calibrated abstention floors (`PRAGYA_MIN_SEMANTIC_SCORE=0.50`, `PRAGYA_MIN_HYBRID_SCORE=0.40`).
- **Claim-First Reasoning & Verification (`reasoning/pragya_engine.py`, `rag/evidence_validator.py`, `rag/text_quality.py`):**
  - **Pass 1:** Packages clean sentences (`<= 2,400` chars), prompts the LLM (`qwen3:4b`, `num_predict=300`, `num_ctx=2048`, `temperature=0`, `think=False`) for up to 3 English claims citing exact sentence IDs (`c<chunk_id>.s<n>`).
  - **Server-Side Verification:** Verifies every sentence ID, sets quotes verbatim from indexed text, validates each claim against its cited sentence(s) (4-state: `SUPPORTED`, `PARTIALLY_SUPPORTED`, `CONTRADICTED`, `UNSUPPORTED`), withholds contradicted/unsupported claims, and abstains (`ABSTAINED_NO_VERIFIED_CLAIMS`) or degrades (`GENERATION_UNAVAILABLE`, HTTP 200) cleanly.
  - **Pass 2 (`POST /translate-claims`):** Translates verified English claims on demand for owner-bound `answer_id`s with numeric-multiset, Latin-acronym, negation-parity, and quantifier-scope integrity checks.
  - **Caching & Providers:** Bounded LRU query-embedding cache, generation-aware answer cache (`cached: true`), configurable `keep_alive` (`30m`) + dual startup warm-up, optional `PRAGYA_OLLAMA_AUTH_TOKEN` Bearer auth, and optional OpenAI-compatible provider behind `PRAGYA_LLM_PROVIDER=openai_compat` (off by default).

### Active Knowledge Base (`gen_4`)
- **Active Generation:** `gen_4` (`848` vectors, `1024`-d, `qwen3-embedding:0.6b`; `gen_3` preserved intact for rollback via `tools/rollback_index.py`).
- **Indexed Documents (3):**
  1. `077194aa2083f03594da53e3723382ad.pdf` — NTA High-Level Committee Report (`375` chunks, `0` garbled)
  2. `School-Education-System-in-India.pdf` — NITI Aayog School Education Report (`468` chunks, `0` garbled)
  3. `PRAGYA_Rural_Education_Transport_Policy_Brief.pdf` — Synthetic Demo Brief (`5` chunks; excluded by default in production via `PRAGYA_INCLUDE_DEMO_DOCS=false`)

---

## 2. Verified vs Not Verified

All numbers below were produced directly by commands in this repository. Dev/in-sample metrics are **not** claims of out-of-sample generalization.

| Area | Status | Measured Evidence & Caveats |
| --- | --- | --- |
| **Automated Test Suite** | **Verified** | `80 passed, 0 failed` (`python -m pytest -p no:cacheprovider -q`) covering auth, RBAC, upload hardening, validator rules, claim-first engine, Pass 2 translation, demo registry, B2 decoder/chunker/rollback, caches/providers, and seed bootstrap. |
| **NTA PDF Garble Elimination (`gen_4`)** | **Verified** | `gen_3` had `234/377` (62.1%) NTA chunks `>=10%` garbled (`26/40` garbled hits across 10 NTA queries). `gen_4` has **`0/848` garbled chunks** (`0` control chars) and **`0/40` garbled hits** on the 10 NTA queries (`+26,722` readable chars gained). |
| **Embedding Compatibility (`gen_4`)** | **Verified** | `python tools/check_embedding_compat.py --sample-size 50 --min-cosine 0.99`: `min_cosine = 1.0`, `mean_cosine = 1.0`, `dim = 1024`. |
| **Faithfulness Validator (Dev Set)** | **Verified (Dev-Only)** | `python eval/faithfulness/run_faithfulness_eval.py` (`dev.jsonl`, 50 pairs, lexical+structural): **`44/50` (88.0%)**, Macro-F1 `0.8562`, **`0/40` false-support**. *Dev set only — run `eval/run_heldout.py` on a blind held-out set for generalization.* |
| **Retrieval Benchmark (`gen_4`, 35 Qs)** | **Verified (In-Sample)** | `eval/run_retrieval_eval.py` on `gen_4`: Recall@1 `83.87%`, Recall@3 `90.32%`, Recall@5 `93.55%`, MRR `0.8774`, Document Accuracy `100%`, Page Accuracy `93.55%`, Abstention `100% (4/4)`. *In-sample benchmark.* |
| **Cross-Lingual Dev Calibration (45 HI/TA/TE Qs)** | **Measured (Dev-Only)** | `eval/crosslingual/run_crosslingual_eval.py` on `gen_4` (`0.50/0.40`): `17/30` gold pass (`HI 9/10, TA 5/10, TE 3/10`), `1/15` unanswerable above floor (`abstain_rec=0.9333`). *Too small (`n=15`/lang) for final conclusion; native-speaker held-out eval needed.* |
| **Latency & Caching (Local 100% CPU)** | **Verified (Local CPU)** | Warm EN: `38.96s–41.13s` (all `SUPPORTED`, 0 timeouts); Repeated cached query: **`0.025s` (25 ms)**; Unanswerable EN: `0.18s`; HI/TA w/ Pass 2: `99.2s–130.2s` (1 Pass 2 timeout at 60s on CPU). *GPU-backed Ollama host recommended for public traffic.* |
| **Out-of-Sample Faithfulness & Native Indic Fluency** | **Not Verified** | Requires the repository owner to populate `eval/heldout/heldout.jsonl` and run `python eval/run_heldout.py`, plus native-speaker review of Hindi/Tamil/Telugu translations. |
| **Live Cloud Deployment** | **Not Verified** | Deployment configs (`Dockerfile`, `render.yaml`, `docs/DEPLOY.md`, Vite prod URL guard) are prepared and unit-tested, but not deployed to live Vercel/Render instances. |

---

## 3. Running Held-Out Evaluation (Repository Owner)

To measure out-of-sample faithfulness on your private held-out dataset without modifying repository state:

1. Place your private JSONL file at `eval/heldout/heldout.jsonl` (each line: `{"id", "category", "language", "claim", "passage", "expected"}`).
2. Run:
   ```bash
   python eval/run_heldout.py --dataset eval/heldout/heldout.jsonl
   ```
3. Inspect `false_support.rate`, `by_category`, and `by_language` in the JSON output.

---

## 4. Quick Start (Local Development)

```bash
# Backend
pip install -r requirements.txt
ollama pull qwen3-embedding:0.6b
ollama pull qwen3:4b
uvicorn backend.main:app --host 127.0.0.1 --port 8000 --workers 1

# Frontend (separate terminal)
cd frontend
npm install
npm run dev
```

For production deployment instructions, environment variable names, persistent disk setup, and rollback procedures, see [docs/DEPLOY.md](docs/DEPLOY.md).

---

## 5. Screenshots & Demo Recording

- **Screenshots:** See [screenshots/README.md](screenshots/README.md) for local capture instructions and recommended views.
- **Pre-Verified Demo Cache:** Run `python tools/record_demo_answers.py --questions-file <your_questions.json>` to precompute up to 10 owner-supplied questions through the real verification pipeline into `data/state/demo_answers.json`, labeled `"Pre-verified example"`.

---

## 6. License

Released under the [MIT License](LICENSE).
