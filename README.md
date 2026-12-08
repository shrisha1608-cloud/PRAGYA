# PRAGYA — Intelligent Access to Public Knowledge (V3)

**PRAGYA** is an offline-first, evidence-grounded Retrieval-Augmented Generation (RAG) platform for exploring, understanding, and verifying information from Indian government reports, committee recommendations, and public policy documents.

---

## 1. Project Overview

PRAGYA combines local vector retrieval (`FAISS` + `qwen3-embedding:0.6b`), local LLM synthesis (`Ollama` + `qwen3:4b`), server-side citation and claim verification, multilingual support (English, Hindi, Tamil, Telugu, and code-mixed queries), and an Indian institutional web interface built with React and Vite.

Every answer returned by PRAGYA is grounded strictly in indexed source passages, checked server-side against retrieved chunks, and linked directly to inspectable source document pages.

---

## 2. Problem Statement

Public policy reports and government committee documents are frequently hundreds of pages long, dense with tables and cross-references, and published primarily in English. General-purpose LLMs often hallucinate statistics, misattribute page numbers, or fabricate quotations when queried about policy details.

PRAGYA addresses these issues by enforcing:
- **Zero-trust LLM verification:** LLM-generated citations, chunk IDs, page numbers, and verbatim quotes are verified server-side against retrieved FAISS chunks.
- **Explicit abstention:** When no indexed passage meets calibrated semantic and hybrid relevance thresholds, PRAGYA abstains rather than guessing.
- **4-state claim validation:** Factual claims are independently classified as `SUPPORTED`, `PARTIALLY_SUPPORTED`, `CONTRADICTED`, or `UNSUPPORTED`.
- **Multilingual accessibility:** Citizens and researchers can query and inspect policy evidence in English, Hindi, Tamil, and Telugu.

---

## 3. System Architecture

```text
┌─────────────────────────────┐         ┌──────────────────────────────────────┐
│  React + Vite Frontend      │  HTTP   │  FastAPI Backend (backend/main.py)   │
│  - PRAGYA V2 Institutional  │ ◄─────► │  - Auth (scrypt + HS256 JWT Cookies) │
│    UI (EN / HI / TA / TE)   │         │  - Rate Limiting & RBAC              │
│  - Clickable Source Modal   │         │  - /ask, /search, /validate-claim    │
│  - Live + Offline Insights  │         │  - /documents/{src}/page/{page}      │
└─────────────────────────────┘         │  - /metrics, /health, /admin/reindex │
                                        └──────────────────┬───────────────────┘
                                                           │
                    ┌──────────────────────────────────────┼────────────────────────────────────┐
                    ▼                                      ▼                                    ▼
┌─────────────────────────────────┐  ┌─────────────────────────────────────┐  ┌─────────────────────────────┐
│  Hybrid Retriever & FAISS       │  │  Reasoning & Verification Engine    │  │  Local Ollama Runtime       │
│  - rag/pdf_vector_store.py      │  │  - reasoning/pragya_engine.py       │  │  - qwen3-embedding:0.6b     │
│  - rag/pdf_retriever.py         │  │  - rag/evidence_validator.py        │  │    (1024-d, multilingual)   │
│  - rag/embedding_model.py       │  │  - rag/language_utils.py            │  │  - qwen3:4b (JSON synthesis)│
│  - Generation-based atomic save │  │  - Cross-doc synthesis & conflicts  │  │  - 100% local / offline     │
└─────────────────────────────────┘  └─────────────────────────────────────┘  └─────────────────────────────┘
```

---

## 4. RAG Pipeline

1. **PDF Extraction (`rag/pdf_loader.py`):** Extracts text page-by-page using PyMuPDF (`fitz`) while preserving original filenames, page numbers, and detected section headings.
2. **Chunking (`rag/chunker.py`):** Splits page text into overlapping evidence chunks with page and section provenance.
3. **Embedding Generation (`rag/embedding_model.py`):** Uses `qwen3-embedding:0.6b` (`1024`-dimensional L2-normalized vectors) via local Ollama with `num_ctx=1024`, bounded CPU batching (`batch_size=8`), 2 concurrent workers, and a persistent SHA-256 disk + memory embedding cache.
4. **Incremental FAISS Persistence (`rag/pdf_vector_store.py`):** Uses generation-based atomic writes (`manifest.json` + versioned `.faiss` and `.json` metadata files) and SHA-256 duplicate detection so incremental indexing never corrupts or duplicates existing vectors.
5. **Hybrid Retrieval (`rag/pdf_retriever.py`):** Combines FAISS semantic similarity (`IndexFlatIP` on normalized vectors) with lexical keyword overlap, calibrated abstention thresholds (`PRAGYA_MIN_SEMANTIC_SCORE=0.50`, `PRAGYA_MIN_HYBRID_SCORE=0.40`), cross-script scoring calibration for non-Latin scripts, and multi-document diversity for comparison queries.

### Current Indexed Knowledge Base (Generation 3)
- **Total Vectors:** `831` (`1024`-dimensional, `READY`)
- **Indexed Documents:** `3`
  1. `PRAGYA_Rural_Education_Transport_Policy_Brief.pdf` (5 pages, vectors `0–4`)
  2. `077194aa2083f03594da53e3723382ad.pdf` (164 indexed pages, vectors `5–381`, NTA High-Level Committee Report)
  3. `School-Education-System-in-India.pdf` (176 indexed pages, vectors `382–830`, NITI Aayog Report)

---

## 5. Citation Verification & Claim Validation

- **Server-Side Citation Verification (`reasoning/pragya_engine.py`):** Every LLM citation is checked against actual retrieved chunks. Fabricated chunk IDs, mismatched sources, wrong page numbers, and non-verbatim quotes are rejected and counted in `verification.rejected_citations`.
- **4-State Claim Validator (`rag/evidence_validator.py`):**
  - `SUPPORTED`: Claim is directly backed by retrieved text with consistent numbers, polarity, and entity relations.
  - `PARTIALLY_SUPPORTED`: Related evidence exists, but key qualifiers or details are incomplete.
  - `CONTRADICTED`: Direct numerical contradiction (with unit-aware matching so percentages and years are never cross-compared), negation/antonym conflict, or reversed causal/directional relationship.
  - `UNSUPPORTED`: Insufficient or absent evidence in retrieved passages.
- **Clickable Source Inspection:** Every citation in Ask PRAGYA and Claim Validation opens the **Source Page Inspector Modal**, backed by `GET /documents/{source}/page/{page}`.

---

## 6. Multilingual Intelligence

- **Supported Languages:** English (`en`), Hindi (`hi`), Tamil (`ta`), Telugu (`te`), plus code-mixed queries (e.g., Hinglish, Tanglish, Tenglish).
- **Language Detection (`rag/language_utils.py`):** Detects Unicode script ratios (Devanagari, Tamil, Telugu, Latin) and code-mixing automatically.
- **Cross-Lingual Retrieval:** Uses `qwen3-embedding:0.6b` with cross-script hybrid score calibration so Hindi, Tamil, and Telugu queries accurately retrieve English policy passages without being penalized for zero ASCII keyword overlap.
- **Grounded Multilingual Generation:** Answers are written in the selected/detected language while preserving official policy names, numbers, dates, and exact verbatim source quotations.

---

## 7. Cross-Document Reasoning & Conflict Detection

When a query asks to compare policies or spans multiple reports:
- `rag/pdf_retriever.py` detects cross-document intent (`is_cross_document_query`) and reserves representation from each relevant indexed document before filling remaining `top_k` slots.
- `reasoning/pragya_engine.py` returns `evidence_by_document` (grouped by source file and sorted pages) and `cross_document_analysis` (`multi_document`, `document_count`, `documents_compared`, `has_conflicts`, `conflicting_claims`).

---

## 8. Retrieval Evaluation & Benchmarks

Evaluated offline using `eval/run_retrieval_eval.py` against `eval/retrieval_eval_dataset.json` (35 ground-truth questions verified directly against indexed passages: 31 answerable + 4 unanswerable/abstention cases across 13 categories and 4 languages).

| Metric | V3 Baseline | V3 Final (After Cross-Lingual & Multi-Doc Calibration) |
| :--- | :---: | :---: |
| **Recall@1** | 83.87% | **90.32%** |
| **Recall@3** | 87.10% | **93.55%** |
| **Recall@5** | 87.10% | **93.55%** |
| **MRR** | 0.8548 | **0.9194** |
| **Document Accuracy** | 93.55% | **100.0%** |
| **Page Accuracy** | 87.10% | **93.55%** |
| **Abstention Accuracy** | 100.0% (4/4) | **100.0% (4/4)** |
| **Hindi / Tamil / Telugu / Code-Mixed Recall@3** | 50% / 50% / 100% / 100% | **100% / 100% / 100% / 100%** |

*Evaluation report is persisted at `data/state/eval_report.json` and displayed separately from live runtime metrics in the Insights dashboard.*

---

## 9. Security & Trustworthiness Architecture

- **Authentication (`backend/auth.py`):** Per-user salted `scrypt` password hashing, HS256 JWT tokens in `HttpOnly` `SameSite=Lax` cookies, server-side token revocation on logout, and role-based access control (`user` vs `admin`).
- **Upload Hardening (`backend/upload_store.py`):** Strict filename sanitization, PDF header + PyMuPDF structural validation, bounded upload size (`MAX_UPLOAD_BYTES`), duplicate protection (`409` or versioned suffix), concurrency semaphore, and atomic writes.
- **Rate Limiting & Safe Errors:** Per-IP sliding-window rate limiter and sanitized client-facing error messages that never leak stack traces or secrets.

---

## 10. API Reference

| Method | Endpoint | Auth | Description |
| :--- | :--- | :---: | :--- |
| `GET` | `/health` | Public | Live runtime health (Ollama, FAISS status, vectors, generation). |
| `GET` | `/metrics` | Public | Live operational telemetry strictly separated from offline benchmark report. |
| `GET` | `/documents` | Public | List indexed and uploading documents with page/chunk counts. |
| `GET` | `/documents/{source}/page/{page}` | Public | Inspect verified indexed chunks and text for a specific document page. |
| `GET` | `/search?q=...` | Public | Hybrid semantic + lexical evidence search with relevance thresholds. |
| `POST` | `/ask` | User | Evidence-grounded Q&A with citation verification, claim validation, and cross-document synthesis. |
| `POST` | `/validate-claim` | User | Standalone 4-state claim validation (`SUPPORTED`, `PARTIALLY_SUPPORTED`, `CONTRADICTED`, `UNSUPPORTED`). |
| `POST` | `/documents/upload` | Admin | Upload and incrementally index a PDF document in the background. |
| `POST` | `/admin/reindex` | Admin | Incrementally index any unindexed PDFs in `data/pdfs/`. |
| `POST` | `/auth/register`, `/auth/login`, `/auth/logout`, `/auth/me` | — | Account registration, login, logout revocation, and session inspection. |

---

## 11. Frontend Architecture

Built with React 18, Vite, and Lucide icons using the **PRAGYA V2 Institutional Design System**:
- Compact collapsible sidebar (`222px`), architectural mastheads, and multi-surface dashboard.
- Full 4-language UI (`frontend/src/locales/{en,hi,ta,te}.json`) persisted in `localStorage`.
- Golden Gateway of India architectural footer with tricolour wave divider.
- Clickable citations with **Source Page Inspector Modal** (`SourceInspectorModal.jsx`) and **Evaluation & Reliability Dashboard** (`Insights` in `WorkspaceSecondary.jsx`).

---

## 12. Installation & Local Setup

### Prerequisites
- Python `3.11+` (tested on `3.13.15`)
- Node.js `18+` (tested on `v24.19.0`)
- [Ollama](https://ollama.com/) running locally with:
  ```bash
  ollama pull qwen3-embedding:0.6b
  ollama pull qwen3:4b
  ```

### Backend Setup
```bash
pip install -r requirements.txt
uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

### Frontend Setup
```bash
cd frontend
npm install
npm run dev
```
Open `http://localhost:5173`.

---

## 13. Running Tests & Evaluation

```bash
# Run complete automated test suite
python -m pytest -v

# Run offline retrieval evaluation benchmark (requires local Ollama)
python eval/run_retrieval_eval.py

# Production frontend build check
cd frontend
npm run build
```

---

## 14. Deployment Guide

- **Frontend (Vercel):** Configured via `frontend/vercel.json` (SPA rewrites + Vite build). Set environment variable `VITE_API_BASE_URL` to your deployed FastAPI backend URL.
- **Backend (Docker / Render):** Use the included `Dockerfile` and `render.yaml`. Set `PRAGYA_ENV=production`, `PRAGYA_JWT_SECRET`, `PRAGYA_CORS_ORIGINS`, and `PRAGYA_OLLAMA_HOST` (pointing to your Ollama host or compatible inference endpoint).

---

## 15. Known Limitations & Transparency Notes

- **PDF Font Encoding Artifact:** Certain bold/italic headings in `077194aa2083f03594da53e3723382ad.pdf` contain a Pdftools SDK ToUnicode CMap offset in the original PDF file; body text extracts cleanly and original PDFs are preserved unmodified.
- **CPU Inference Latency:** On CPU-only hosts without GPU acceleration, `qwen3:4b` generation and embedding batches take several seconds per request.
- **Offline Evaluation Scope:** Retrieval metrics reflect the 35-question verified dataset over the 3 currently indexed policy documents; adding new documents should be followed by re-running `eval/run_retrieval_eval.py`.

---

## 16. License & Academic Disclaimer

PRAGYA is an independent academic project. It is **not** affiliated with, endorsed by, or operated by the Government of India or any government ministry or department. Government documents remain the property of their respective publishers.
