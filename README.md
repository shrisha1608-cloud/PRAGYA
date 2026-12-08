# PRAGYA

Offline-first, evidence-grounded public policy intelligence application. It uses a local Ollama Qwen runtime, an incrementally updated atomic FAISS evidence index, server-side claim & citation verification, backend JWT authentication, and a React/Vite frontend.

## Architecture

- **Frontend (`frontend/`)**: React + Vite with route-level `React.lazy` code splitting, multilingual UI (English, Hindi, Tamil, Telugu), and backend-authenticated sessions.
- **Backend API (`backend/`)**: FastAPI with scrypt password hashing, HS256 JWT + HttpOnly cookie auth, role-based access control, hardened PDF upload validation, rate limiting, and structured logging.
- **RAG & Vector Store (`rag/`)**: Atomic generation-based FAISS (`IndexFlatIP` cosine similarity) with shared read/write locking, configurable relevance thresholds, and Unicode-aware multilingual claim validation (numerical, negation/polarity, and reversed-relationship checks).
- **Reasoning Engine (`reasoning/pragya_engine.py`)**: Enforces relevance abstention, verifies every LLM-suggested chunk ID, source, page, and quotation server-side, and validates every claim independently.

---

## Fresh Clone Setup

### 1. Backend environment

Install Python 3.11+ and pinned dependencies:

```powershell
python -m pip install -r requirements.txt
```

Copy `.env.example` to `.env` and set a strong `PRAGYA_JWT_SECRET` (required when `PRAGYA_ENV=production`):

```powershell
Copy-Item .env.example .env
```

### 2. Local Ollama models

Ensure Ollama is running locally and pull the configured models:

```powershell
ollama pull qwen3:4b
ollama pull qwen3-embedding:0.6b
```

### 3. Initialize the FAISS evidence index

> **Important:** The FAISS index (`data/index/`) is **not** pre-committed in a fresh clone. It is generated locally from the PDFs in `data/pdfs/`.

Build the initial index before querying (or upload PDFs as an admin once the server is running):

```powershell
python -m rag.pdf_vector_store
```

If the index ever needs to be rebuilt from scratch (recovery path):

```powershell
Remove-Item -Recurse -Force data\index
python -m rag.pdf_vector_store
```

When no index exists yet, PRAGYA remains healthy and responds gracefully (`evidence_index: "UNAVAILABLE"`, abstaining on `/ask` and returning `retrieval_status: "NO_INDEX"` on `/search` and `/validate-claim`).

### 4. Start the backend API

```powershell
python -m uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000
```

### 5. Install and start the frontend

```powershell
cd frontend
npm ci
npm run dev
```

Open `http://127.0.0.1:5173`.

---

## Authentication

PRAGYA ships with **no hardcoded credentials**. On a fresh installation:

- Visit `/get-started` in the UI to register the initial Administrator account (or configure `PRAGYA_BOOTSTRAP_ADMIN_EMAIL` and `PRAGYA_BOOTSTRAP_ADMIN_PASSWORD` in `.env`).
- Standard users can query `/ask` and `/validate-claim`.
- Administrator privileges are enforced server-side for `POST /documents/upload` and `POST /admin/reindex`.

---

## API Routes

### Public
- `GET /health` — local Ollama, model, and FAISS index status
- `GET /documents` — indexed document metadata and persistent upload job states
- `GET /search?q=...` — hybrid retrieval with relevance threshold filtering
- `GET /auth/status`, `POST /auth/register`, `POST /auth/login`

### Authenticated (`Bearer` token or HttpOnly session cookie)
- `GET /auth/me`, `POST /auth/logout` (revokes token server-side)
- `POST /ask` — evidence-grounded policy analysis with server-verified citations, validated claims, and relevance abstention
- `POST /validate-claim` — multilingual, numerical-, negation-, and relation-aware claim validation

### Administrator Only
- `POST /documents/upload` — validates PDF signature, structure, size (`PRAGYA_MAX_UPLOAD_SIZE_MB`), and duplicates, then indexes incrementally
- `POST /admin/reindex` — incrementally indexes any unindexed PDFs in `data/pdfs/`

---

## Testing

Install dev dependencies and run the offline pytest suite (no running Ollama required):

```powershell
python -m pip install -r requirements-dev.txt
python -m pytest -v
```

Run the frontend production build:

```powershell
cd frontend
npm run build
```
