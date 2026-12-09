# PRAGYA

**Evidence-Grounded Public Policy Intelligence Platform for Indian Government Documents**

> Offline-first, claim-first Retrieval-Augmented Generation (RAG) with server-side sentence verification, forensic PDF font-shift decoding, atomic FAISS index generations, and transparent multilingual support.

---

## 1. Project Overview

**PRAGYA** is an offline-first, evidence-grounded document Q&A and claim-verification platform built for Indian government reports, committee recommendations, and public policy PDFs. Instead of displaying free-form LLM prose with unverified citations, PRAGYA runs a **claim-first, sentence-cited pipeline**: the LLM proposes concise claims referencing opaque sentence labels (`[S1]`, `[S2]`, ...), and the backend independently verifies every citation, substitutes verbatim source quotes from indexed text, validates each claim against its cited sentence(s), and withholds unsupported or contradicted claims before composing the final answer.

---

## 2. Problem Statement

Public policy reports and institutional committee documents in India are often hundreds of pages long, dense with tables and figures, published primarily in English, and occasionally corrupted at the PDF font-encoding layer (for example, `234/377` chunks — `62.1%` — of the indexed NTA High-Level Committee Report contained shifted-glyph control characters under naive text extraction). Standard RAG wrappers suffer from four failure modes on such corpora:

1. **Fabricated or misattributed citations** — models invent page numbers, misquote passages, or cite off-by-one sentences.
2. **Silent hallucination on weak evidence** — models answer out-of-scope or misleading-premise questions instead of abstaining.
3. **Corrupted PDF ingestion** — shifted font tables index unreadable control characters straight into the vector store.
4. **Opaque multilingual errors** — translating unverified text or dropping numbers/acronyms/negations silently corrupts factual claims.

---

## 3. Why PRAGYA Is Different

- **Zero-trust server-side verification:** Every claim is validated server-side against only its own cited sentence(s) using a 4-state rule-based validator (`SUPPORTED`, `PARTIALLY_SUPPORTED`, `CONTRADICTED`, `UNSUPPORTED`). Contradicted and unsupported claims are withheld rather than displayed as verified facts.
- **Forensic PDF recovery (`gen_4`):** A per-span `+29` shifted-font decoder gated by an English dictionary hit-rate `>= 0.80` eliminated all `234/377` garbled NTA chunks (`0/848` garbled chunks in `gen_4`, `+26,722` readable characters gained across 10 NTA test queries) while preserving the previous `gen_3` index untouched for rollback.
- **Heading-only & short-fragment guard:** Heading-only or bare-caption chunks (such as an ALL-CAPS title page) cannot serve as sole evidence for a factual claim.
- **Honest failure & abstention UX:** Network/API errors render an explicit error state; LLM failures return HTTP `200` `GENERATION_UNAVAILABLE` with retrieved sentences explicitly badged `"retrieved context, not cited by the model"`. The frontend never silently falls back to canned answers.
- **Transparent evaluation:** Every metric in this README distinguishes automated mocked tests, development/in-sample datasets, local CPU measurements, and unverified areas.

---

## 4. Key Features

- **Claim-First Sentence-Cited Q&A (`POST /ask`):** Compact evidence packaging (`<= 2,400` chars) with opaque sequential labels (`[S1]`, `[S2]`, ...) mapped server-side to internal `c<chunk_id>.s<n>` IDs, preventing off-by-one citation drift.
- **4-State Claim Validation (`POST /validate-claim`):** Standalone and inline verification checking lexical/structural support, clause-level number binding, negation parity, quantifier scope escalation, and unit-aware numeric mismatches.
- **Clickable Source Page Inspector (`GET /documents/{source}/page/{page}`):** Inspect full extracted chunks for any cited page (including multi-page chunks).
- **On-Demand Multilingual Translation (`POST /translate-claims`):** Two-pass design — verify claims in English first, then translate verified claims for owner-bound `answer_id`s with number-multiset, Latin-acronym, negation-parity, and quantifier-scope integrity checks, displayed with an explicit `"Machine translation of the verified English claim"` label.
- **Atomic Generation-Based FAISS Persistence & Rollback:** Versioned generations under `data/index/generations/gen_<N>/` with atomic manifest swaps (`os.replace`) and one-command rollback ([tools/rollback_index.py](tools/rollback_index.py)).
- **Document Registry & Demo Separation:** Synthetic demo PDFs are tagged `doc_type: "demo"`, badged `"Demo document"` in the UI, and excluded by default in production (`PRAGYA_INCLUDE_DEMO_DOCS=false`).
- **Hardened Authentication & Uploads:** `scrypt` salted password hashing, HS256 JWT in `HttpOnly; SameSite=Lax` cookies, persisted token revocation (`revoked_tokens.json`), proxy-aware rate limiting, and PDF upload validation (size cap, `%PDF-` header, encrypted-PDF rejection, `<= 1000` page cap).

---

## 5. System Architecture

```mermaid
flowchart LR
    UI["React + Vite Frontend\n(EN / HI / TA / TE)"] -->|HTTP + HttpOnly Cookie| API["FastAPI Backend\n(Auth, RBAC, Rate Limit, Seed)"]
    API --> RET["Hybrid Retriever\n(FAISS IndexFlatIP + Lexical)"]
    RET --> IDX["Atomic FAISS Generations\n(gen_4: 848x1024-d, gen_3 rollback)"]
    API --> ENG["Claim-First Engine\n(Pass 1 Opaque Labels + Pass 2 MT)"]
    ENG --> TQ["Text-Quality Guard\n(Garble + Heading/Short Filter)"]
    ENG --> VAL["Server Evidence Validator\n(4-State: SUPPORTED / PARTIAL / CONTRADICTED / UNSUPPORTED)"]
    ENG --> LLM["Model Service\n(Ollama qwen3:4b + qwen3-embedding:0.6b)"]
    RET --> LLM
```

---

## 6. Technology Stack

| Layer | Technologies |
| --- | --- |
| **Backend API** | Python 3.13, FastAPI `0.141.1`, Uvicorn `0.52.4`, `python-multipart`, `python-dotenv` |
| **Vector Search & Numerics** | `faiss-cpu` `1.15.0` (`IndexFlatIP`, L2-normalized cosine), NumPy `2.5.3` |
| **PDF Ingestion** | PyMuPDF (`pymupdf` `1.28.2`) with per-span dict extraction and `+29` font-shift recovery |
| **Model Runtime** | Ollama (`ollama` `0.6.2`) serving `qwen3:4b` (generation, `temperature=0`, `think=False`, `num_ctx=2048`) and `qwen3-embedding:0.6b` (`1024`-d embeddings, `num_ctx=1024`); optional OpenAI-compatible provider behind `PRAGYA_LLM_PROVIDER=openai_compat` (off by default) |
| **Frontend** | React `19.2.8`, React Router `7.18.3`, Vite `8.2.2`, `framer-motion`, `lucide-react`, custom JSON i18n (`en`, `hi`, `ta`, `te`) |
| **Testing & CI** | `pytest`, GitHub Actions ([.github/workflows/ci.yml](.github/workflows/ci.yml): `ruff` + `pytest` + `vite build`) |
| **Deployment Configs (Unverified Live)** | [Dockerfile](Dockerfile) (`--workers 1`, non-root `pragya`, `HEALTHCHECK`), [render.yaml](render.yaml) (persistent disk), [frontend/vercel.json](frontend/vercel.json) (SPA rewrite) |

---

## 7. How the RAG Pipeline Works

1. **PDF Extraction ([rag/pdf_loader.py](rag/pdf_loader.py)):** Inspects pages via PyMuPDF. Clean pages are extracted directly; pages containing shifted control characters (`0x01–0x1F` excl. `\n\t\r`) or `Þ` undergo per-span `+29` glyph decoding (`Þ -> fi`, literal spaces preserved) accepted only when the decoded English dictionary hit-rate is `>= 0.80`. Tracks `printed_page` and per-page `unreadable_ratio`.
2. **Paragraph-Aware Chunking ([rag/pdf_chunker.py](rag/pdf_chunker.py)):** Removes repeated headers/footers and TOC/reference-only blocks, repairs lowercase line-wrap hyphens while preserving numeric ranges (`2024-25`), splits on `.!?।॥` with figure-safe `~150`-character overlap, uses Unicode-aware Indic word counting, quarantines chunks with control characters or `>= 30%` unreadable pages, and attaches `text_sha256`, `start_char`, `end_char`, and `printed_page`.
3. **Embedding & Atomic Storage ([rag/embedding_model.py](rag/embedding_model.py), [rag/pdf_vector_store.py](rag/pdf_vector_store.py)):** Embeds chunks in batches of 8 with `qwen3-embedding:0.6b` (`1024`-d, L2-normalized), persists a SHA-256 disk/memory embedding cache plus a bounded in-memory LRU query-embedding cache, and commits new generations atomically via staging verification + `os.replace`.
4. **Hybrid Retrieval ([rag/pdf_retriever.py](rag/pdf_retriever.py)):** Combines FAISS cosine similarity with lexical keyword overlap, enforcing calibrated abstention floors (`PRAGYA_MIN_SEMANTIC_SCORE=0.50`, `PRAGYA_MIN_HYBRID_SCORE=0.40`), cross-script hybrid weighting for non-Latin queries, and multi-document diversity for comparison queries.

### Current Prototype Corpus (`gen_4`, 848 Vectors)
- `077194aa2083f03594da53e3723382ad.pdf` — NTA High-Level Committee Report (`375` chunks, `0` garbled)
- `School-Education-System-in-India.pdf` — NITI Aayog School Education Report (`468` chunks, `0` garbled)
- `PRAGYA_Rural_Education_Transport_Policy_Brief.pdf` — Synthetic demo brief (`5` chunks; tagged `doc_type: "demo"`, excluded by default in production)

*(Previous `gen_3` — 831 vectors — is preserved untouched under `data/index/generations/gen_3/` and backed up at `data/index_backup_gen3/`.)*

---

## 8. Claim Verification & Evidence Traceability

1. **Serving-Time Packaging ([rag/text_quality.py](rag/text_quality.py)):** Splits retrieved chunks into sentences (protecting decimals, abbreviations, and initials), excludes garbled sentences, flags heading-only/very-short fragments via `is_heading_or_short()`, and packs up to `2,400` characters. If no substantive prose exists, the engine abstains without calling the LLM (`ABSTAINED_NO_VERIFIED_CLAIMS`, `text_quality.non_substantive_only=true`).
2. **Pass 1 Generation ([reasoning/pragya_engine.py](reasoning/pragya_engine.py)):** Prompts `qwen3:4b` (`num_predict=300`, `num_ctx=2048`, `temperature=0`, `think=False`) with opaque labels `[S1]`, `[S2]`, ... for up to 3 English claims.
3. **Server-Side Verification ([rag/evidence_validator.py](rag/evidence_validator.py)):** Resolves each label (single or two consecutive sentences in the same chunk), rejects unknown/non-consecutive IDs, withholds claims citing only heading/short sentences, sets `quote` verbatim from indexed text, and validates each claim strictly against its cited sentence(s).
4. **Composing & Withholding:** `answer_text` is assembled server-side **only** from `SUPPORTED` and `PARTIALLY_SUPPORTED` claims. `CONTRADICTED` and `UNSUPPORTED` claims are moved to `withheld_claims`. If zero claims survive, PRAGYA abstains (`ABSTAINED_NO_VERIFIED_CLAIMS`) and labels any shown context as `"retrieved context, not cited by the model"`.
5. **Frontend Failure Behaviour ([frontend/src/pages/AskPragya.jsx](frontend/src/pages/AskPragya.jsx), [frontend/src/services/api.js](frontend/src/services/api.js)):**
   - **No silent fallback to canned answers.**
   - Network/API errors and request timeouts (`135s` `/ask`, `70s` `/translate-claims`) display an explicit `<ErrorState />`.
   - Model failures return HTTP `200` `GENERATION_UNAVAILABLE`, distinguishing unverified retrieved context from model-cited evidence.
   - Offline snapshots from [tools/record_demo_answers.py](tools/record_demo_answers.py) (`data/state/demo_answers.json`) are **not** automatically served by `/ask`.
   - Demo-brief passages display a `"Demo document"` badge; in-memory LRU cache hits display a `"Cached"` badge.

---

## 9. Supported Languages

- **UI Locales:** English (`en`), Hindi (`hi`), Tamil (`ta`), and Telugu (`te`) via [frontend/src/locales/](frontend/src/locales/).
- **Query & Answer Flow:** Automatic script detection ([rag/language_utils.py](rag/language_utils.py), `non_latin_ratio >= 0.20`, code-mixed detection). Pass 1 verifies claims in English; when UI language is non-English, `AskPragya.jsx` triggers Pass 2 (`POST /translate-claims`) with numeric-multiset, Latin-acronym, negation-parity, and quantifier-scope checks, and labels translated claims `"Machine translation of the verified English claim"` with an expandable `"Verified original"`. If Pass 2 fails or times out, the UI retains the verified English claims cleanly.

---

## 10. Application Screenshots

*All screenshots below were captured from the live local development stack (`127.0.0.1`, active `gen_4` FAISS index, local Ollama `qwen3:4b` + `qwen3-embedding:0.6b`) using a fictional local test account (`Demo Analyst`). They illustrate local functionality, not a public cloud deployment.*

### Landing & Workspace Overview

![PRAGYA Public Landing Page](screenshots/01_home.png)
*Public landing page (`/`) introducing PRAGYA's offline-first, server-verified citation workflow and multilingual document exploration.*

![PRAGYA Workspace Dashboard](screenshots/06_dashboard.png)
*Authenticated workspace dashboard (`/workspace`) showing live `READY` status for the active `gen_4` index (`848` vectors across `3` indexed documents and `342` indexed pages).*

### Evidence-Grounded Q&A, Source Inspection & Claim Validation

![Ask PRAGYA Verified Answer](screenshots/02_ask_pragya_verified.png)
*Ask PRAGYA (`/workspace/ask`) answering an NTA submission-date query with server-side claim verification (`Supported: 1`, `Withheld: 1`, `Rejected citations: 0`), verbatim source quotation, and clickable source inspection.*

![Source Page Inspector Modal](screenshots/03_source_inspector.png)
*Source Page Inspector modal opened from a verified citation (`077194aa2083f03594da53e3723382ad.pdf`, Page 1, `Chunk #0`), displaying the decoded front-matter passage recovered by the Stage 7 `+29` font-shift decoder.*

![Claim Validation Verdict](screenshots/04_claim_validation.png)
*Standalone Claim Validation (`/workspace/claims`) verifying a factual statement as `Supported` (`Evidence Strength: MEDIUM`) alongside ranked supporting passages from the active corpus.*

### Document Corpus & Telemetry

![Evidence Library](screenshots/05_evidence_library.png)
*Evidence Library (`/workspace/evidence`) listing the 3 indexed documents (`375`, `5`, and `468` chunks = `848` total), including the explicitly labelled synthetic demo brief (`PRAGYA Rural Education & Transport Policy Brief (Demo)`).*

![Insights Dashboard](screenshots/07_insights.png)
*Insights dashboard (`/workspace/insights`) strictly separating Live Operational Telemetry from the Offline Retrieval Evaluation Benchmark. **Provenance note:** the offline benchmark panel reads the unmodified `data/state/eval_report.json` from `gen_3` (Recall@1 `90.3%`, Recall@3/5 `93.5%`, MRR `0.9194`), while the active application index serving live queries is `gen_4` (`848` vectors; see Section 14 for `gen_4` evaluation metrics).*

### Demo Recording & Capture Guide
- **Capture Guidelines:** See [screenshots/README.md](screenshots/README.md).
- **Pre-Verified Demo Snapshots:** To record up to 10 owner-supplied questions through the live verification pipeline into an offline JSON artifact labeled `"Pre-verified example"`:
  ```bash
  python tools/record_demo_answers.py --questions-file <your_questions.json> --output data/state/demo_answers.json
  ```

---

## 11. Installation & Local Setup

### Prerequisites
- Python 3.12+ (tested on Python 3.13)
- Node.js 20+ (CI uses Node 22)
- [Ollama](https://ollama.com/) running locally on `http://127.0.0.1:11434`

### Backend Setup
```bash
pip install -r requirements.txt
ollama pull qwen3-embedding:0.6b
ollama pull qwen3:4b
cp .env.example .env
uvicorn backend.main:app --host 127.0.0.1 --port 8000 --workers 1
```

### Frontend Setup (Separate Terminal)
```bash
cd frontend
npm install
npm run dev
```
Open `http://127.0.0.1:5173`.

### Running Tests
```bash
python -m pytest -p no:cacheprovider -q
```

For production deployment configs, persistent disk seeding, and rollback instructions, see [docs/DEPLOY.md](docs/DEPLOY.md).

---

## 12. Environment Variables

Full templates are in [.env.example](.env.example) and [docs/DEPLOY.md](docs/DEPLOY.md). Key variables:

| Variable | Default | Purpose |
| --- | --- | --- |
| `PRAGYA_ENV` | `development` | `development` or `production` (production enforces JWT secret, blocks `*`/`localhost` CORS, disables open registration & demo docs) |
| `PRAGYA_JWT_SECRET` | *(ephemeral in dev; required in prod)* | HMAC-SHA256 signing secret for session tokens |
| `PRAGYA_CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | Allowed frontend origin(s) |
| `PRAGYA_DATA_DIR` | `./data` | Root directory for mutable state (`users.json`, `revoked_tokens.json`, `pdfs/`, `index/`) |
| `PRAGYA_SEED_DIR` | *(unset)* | Read-only seed directory copied & SHA-256-verified on first boot into an empty `PRAGYA_DATA_DIR` |
| `PRAGYA_TRUSTED_PROXY_HOPS` | `0` (`1` in `render.yaml`) | Rightmost proxy hops trusted for `X-Forwarded-For` rate limiting |
| `PRAGYA_ALLOW_REGISTRATION` | `true` (dev) / `false` (prod) | Controls `POST /auth/register` |
| `PRAGYA_INCLUDE_DEMO_DOCS` | `true` (dev) / `false` (prod) | Includes/excludes synthetic demo PDF from retrieval |
| `PRAGYA_BOOTSTRAP_ADMIN_EMAIL` / `_PASSWORD` | *(unset)* | Seeds initial administrator account on startup |
| `OLLAMA_HOST` | `http://127.0.0.1:11434` | Local or remote Ollama base URL |
| `PRAGYA_OLLAMA_AUTH_TOKEN` | *(unset)* | Optional `Authorization: Bearer ...` header for remote Ollama |
| `PRAGYA_QWEN_MODEL` / `PRAGYA_EMBEDDING_MODEL` | `qwen3:4b` / `qwen3-embedding:0.6b` | Generation and `1024`-d embedding models |
| `PRAGYA_LLM_KEEP_ALIVE` / `PRAGYA_EMBEDDING_KEEP_ALIVE` | `30m` / `30m` | Keeps models resident in Ollama memory |
| `PRAGYA_MIN_SEMANTIC_SCORE` / `PRAGYA_MIN_HYBRID_SCORE` | `0.50` / `0.40` | Retrieval abstention thresholds |
| `VITE_API_BASE_URL` *(frontend)* | `http://127.0.0.1:8000` (dev only) | Backend URL; production `vite build` aborts if missing or localhost |

---

## 13. API Overview

| Method & Path | Auth | Description |
| --- | --- | --- |
| `GET /health` | Public | Backend health, active index generation, and vector count |
| `GET /auth/status` | Public | Registration availability and bootstrap status |
| `POST /auth/register` | Public (dev) / Blocked (prod) | Create user account (`scrypt` hash; only bootstrap email gets initial `admin` in prod) |
| `POST /auth/login` | Public | Issue HS256 JWT + `HttpOnly; SameSite=Lax` cookie |
| `POST /auth/logout` | Authenticated | Revoke JWT JTI (persisted to `revoked_tokens.json`) and clear cookie |
| `GET /auth/me` | Authenticated | Return current authenticated user profile |
| `GET /documents` | Public | List indexed documents with registry metadata (`official` vs `demo`) |
| `GET /documents/{source}/page/{page}` | Public | Inspect all indexed chunks covering a document page |
| `GET /search?q=...` | Public | Hybrid semantic + lexical search (`q <= 1000` chars) |
| `POST /ask` | Authenticated | Claim-first, sentence-cited Q&A with server-side verification |
| `POST /translate-claims` | Authenticated (owner-bound) | Pass 2 verified-claim translation for an existing `answer_id` (`404` cross-user) |
| `POST /validate-claim` | Authenticated | Standalone 4-state claim validation against indexed passages |
| `GET /metrics` | Public | Separate live runtime telemetry and offline evaluation report |
| `POST /documents/upload` | Admin | Hardened PDF upload (size, `%PDF-`, unencrypted, `<= 1000` pages) + incremental indexing |
| `POST /admin/reindex` | Admin | Administrative reindex trigger (guarded by `PRAGYA_ALLOW_REINDEX`) |

---

## 14. Evaluation & Benchmark Results

All numbers below were produced directly by commands in this repository. Development and in-sample metrics are **not** evidence of out-of-sample generalization.

| Evaluation | Measured Result | Scope & Caveats |
| --- | --- | --- |
| **Automated Test Suite** (`python -m pytest -p no:cacheprovider -q`) | **`103 passed, 0 failed, 0 skipped`** (`5.58s`) | Offline unit & API tests: `25` mock LLM calls, `11` mock embeddings/Ollama, `19` use synthetic retrieval payloads, `11` use isolated temporary FAISS indexes, `0` call a live LLM, `0` mutate `data/index/`. |
| **NTA PDF Garble Elimination (`gen_4`)** | **`0/848` garbled chunks** (`0` control chars); **`0/40` garbled hits** on 10 NTA queries (`+26,722` readable chars gained) | Compared against `gen_3` (`234/377` = `62.1%` NTA chunks `>=10%` garbled; `26/40` garbled hits). |
| **Embedding Compatibility (`gen_4`)** | **`min_cosine = 1.0`, `mean_cosine = 1.0`** (`50` sampled chunks, `1024`-d) | Verified via `python tools/check_embedding_compat.py --sample-size 50 --min-cosine 0.99`. |
| **Faithfulness Validator (Dev Set)** (`eval/faithfulness/run_faithfulness_eval.py`) | **`44/50` (`88.0%`)**, Macro-F1 **`0.8562`**, **`0/40` false-support** | **Dev-only:** `dev.jsonl` (50 pairs, only 4 non-English) was authored by the same agent that implemented the validator. Run `python eval/run_heldout.py` on a blind held-out dataset for generalization. |
| **Retrieval Benchmark (`gen_4`, 35 Qs)** (`eval/run_retrieval_eval.py`) | Recall@1 **`83.87%`**, Recall@3 **`90.32%`**, Recall@5 **`93.55%`**, MRR **`0.8774`**, Doc Acc **`100%`**, Page Acc **`93.55%`**, Abstention **`100%` (4/4)** | **In-sample** benchmark on the 3 indexed documents. |
| **Cross-Lingual Dev Calibration (`gen_4`, 45 HI/TA/TE Qs)** (`eval/crosslingual/run_crosslingual_eval.py`) | **`17/30` (~57%) gold pass** (`HI 9/10`, `TA 5/10`, `TE 3/10`), **`1/15` unanswerable above floor** (`abstain_rec=0.9333`) | **Dev-only** (`0.50/0.40` thresholds); small sample (`n=15`/language). |

### gen_3 → gen_4 comparison

Comparing `gen_3` (831 vectors) and `gen_4` (848 vectors) on the 35-question in-sample retrieval evaluation:

- **31 of 35** questions had identical rank, top page, and hit/abstention status.
- **Q24** improved from a miss to rank 5 because NTA page 91 was decoded successfully.
- **Q23** and **Q35** shifted from rank 1 to rank 2 because of chunk boundary/overlap changes.
- **Q16** dropped from rank 2 to outside the top 5 because newly decoded Executive Summary passages outranked the specific Annexure-2 passage on page 163; the gold sentence for Q16 remains present in `gen_4` metadata.
- **No gold content was lost**, and overall **Recall@5 remained 93.55%**.

*Note: These are results from a 35-question in-sample retrieval evaluation; they are not independent validation or precision measurements, and the shift reflects trade-offs rather than a universal improvement or regression.*

### Running Blind Held-Out Evaluation (Repository Owner)
Place a private JSONL file at `eval/heldout/heldout.jsonl` (`{"id", "category", "language", "claim", "passage", "expected"}`) and run:
```bash
python eval/run_heldout.py --dataset eval/heldout/heldout.jsonl
```

---

## 15. Latency & Caching Measurements (Local CPU Test Run)

> **Important:** These are **local measurements from a small 11-query test run**, not production benchmarks.
> **Hardware:** Intel Core i5-1334U (12 logical cores), 15.65 GB RAM, local Ollama running 100% on CPU (no GPU), unified `num_ctx=2048`.

| Measurement | Actual Result | Sample Size / Notes |
| --- | --- | --- |
| **Query embedding** | **`132.4 ms`** | Single fresh query (`qwen3-embedding:0.6b`) |
| **Hybrid FAISS retrieval** | **`24.6 ms`** | Single fresh query (`848` vectors) |
| **English end-to-end (warm, answerable)** | **`19.95 – 43.60 s`** (median **`29.39 s`**) | 6 English queries (`19.95s`, `25.55s`, `28.31s`, `30.46s`, `31.42s`, `43.60s`) |
| **English unanswerable (abstention)** | **`0.202 s`** | 1 out-of-scope query (`NO_RELEVANT_EVIDENCE`) |
| **Hindi with Pass 2 translation** | **`89.27 s`** | 1 query (`44.78s` Pass 1 + `44.49s` Pass 2, `p2_status=ok`) |
| **Tamil with Pass 2 translation** | **`108.00 s`** | 1 query (`62.67s` Pass 1 + `45.33s` Pass 2, `p2_status=ok`) |
| **Telugu with Pass 2 translation** | **`31.04 s`** | 1 query (`15.23s` Pass 1 + `15.81s` Pass 2; Pass 2 returned `unavailable` in that run prior to the Stage 11 list-prefix fix) |
| **Cached repeat query** | **`35 ms`** (`0.035 s`) | 1 repeated query (`cached: true`, full verification payload preserved) |

---

## 16. Security & Reliability Considerations

- **Authentication & Session Isolation:** Per-user salted `scrypt` hashing, HS256 JWTs in `HttpOnly; SameSite=Lax` cookies (`Secure` when `PRAGYA_ENV=production`), persisted logout revocation (`revoked_tokens.json`), and owner-bound `answer_id`s (`404` on cross-user `/translate-claims`).
- **Production Startup Guards:** In `production`, startup refuses to boot if `PRAGYA_JWT_SECRET` is missing or if `PRAGYA_CORS_ORIGINS` contains `*`, `localhost`, or `127.0.0.1`; public registration defaults to disabled (`403`), and only `PRAGYA_BOOTSTRAP_ADMIN_EMAIL` can receive initial `admin` privileges.
- **Upload & API Hardening:** Proxy-aware rate limiting (`PRAGYA_TRUSTED_PROXY_HOPS`), `/search` query length cap (`<= 1000` chars), PDF magic-header + PyMuPDF structural check, encrypted-PDF rejection, `<= 1000` page limit, and bounded upload concurrency.
- **Single-Worker Constraint:** Mutable state (`users.json`, `revoked_tokens.json`, `upload_status.json`, `runtime_metrics.json`, FAISS generations) and in-process caches/rate-limit buckets require `--workers 1` on a single persistent disk.

---

## 17. Known Limitations

- **Small prototype corpus:** Only **3 documents** are indexed (`848` vectors), and **1 of the 3** (`PRAGYA_Rural_Education_Transport_Policy_Brief.pdf`) is a synthetic demo brief.
- **Cross-lingual retrieval gaps:** Cross-lingual retrieval found the gold passage for **`17/30` (~57%)** Hindi, Tamil, and Telugu development queries at `0.50/0.40` thresholds; **Tamil (`5/10`) and Telugu (`3/10`) retrieval need improvement**.
- **Development-only faithfulness data (independent held-out evaluation pending):** `eval/faithfulness/dev.jsonl` was created by the same agent that implemented the validator and contains **only 4 non-English pairs** (`2` HI, `1` TA, `1` TE). Independent blind held-out evaluation (`eval/run_heldout.py`) is still pending and has not yet been completed.
- **Multilingual faithfulness not independently validated:** The two official government PDFs in the corpus (`077194aa2083f03594da53e3723382ad.pdf` and `School-Education-System-in-India.pdf`) are English-only and do not provide usable native Hindi, Tamil, or Telugu evaluation material. Multilingual faithfulness is therefore not independently validated, and language-specific negation/quantifier rules and machine-translated Indic outputs have not been reviewed by native Hindi, Tamil, and Telugu speakers.
- **Rule-based lexical validator:** The production validator is lexical and structural (not a neural semantic entailment model). **Valid paraphrases with low lexical overlap may be conservatively withheld**, and multi-number verbatim sentences with internal commas can occasionally trigger conservative clause-binding rejections.
- **CPU latency & unverified cloud deployment:** Local CPU inference (`20–44 s` EN, `89–108 s` HI/TA) is unsuitable for concurrent public traffic without a GPU-backed inference host. **Public cloud deployment (Docker build, live Render/Vercel hosting, HTTPS cross-subdomain cookies) and horizontal scalability have not been established.**

---

## 18. Future Improvements

1. Run blind held-out faithfulness evaluation (`eval/run_heldout.py`) and native-speaker review of Hindi, Tamil, and Telugu translations and negation/quantifier lists.
2. Improve Tamil and Telugu cross-lingual retrieval (e.g., query translation or multilingual reranking) without raising unanswerable false-accept rates.
3. Add a calibrated lightweight entailment/paraphrase verifier (keeping false-support strictly bounded) to reduce conservative withholding of valid paraphrases.
4. Provision and benchmark a GPU-backed remote Ollama host, test `docker build` and staging Render/Vercel deployment under one parent domain, and capture UI screenshots in [screenshots/](screenshots/README.md).
5. Migrate JSON state and in-process caches to Postgres + Redis if horizontal scaling beyond `--workers 1` is needed.

---

## 19. Project Structure

```text
.
├── backend/                  # FastAPI app, auth, config, upload/metrics stores, registry, seed bootstrap
├── rag/                      # PDF loader (+29 decoder), chunker, FAISS store, hybrid retriever, validator, text_quality
├── reasoning/                # Claim-first engine (Pass 1 opaque labels, Pass 2 translation, LRU answer cache)
├── llm/                      # Model client (Ollama default + optional Bearer auth / OpenAI-compat flag)
├── frontend/                 # React 19 + Vite 8 institutional UI (EN/HI/TA/TE locales, Source Inspector Modal)
├── tools/                    # rollback_index.py, check_embedding_compat.py, build_demo_answers.py, record_demo_answers.py
├── eval/                     # Retrieval eval (35 Qs), faithfulness dev harness (50 pairs), cross-lingual dev harness (45 Qs), run_heldout.py
├── tests/                    # 103 offline pytest tests across 12 modules
├── docs/                     # DEPLOY.md (production deployment & rollback guide)
├── screenshots/              # Screenshot capture instructions (README.md)
├── Dockerfile                # Production single-worker container with read-only seed & HEALTHCHECK
├── render.yaml               # Render service blueprint with 5 GB persistent disk
├── LICENSE                   # MIT License
└── README.md
```

---

## 20. License

Released under the [MIT License](LICENSE).
