# PRAGYA Production Deployment Guide

This guide describes how to deploy PRAGYA safely to production (**Vercel** for the React frontend, **Render** Docker web service with a persistent disk for the FastAPI backend, and a **remote Ollama** inference host serving `qwen3:4b` and `qwen3-embedding:0.6b`).

---

## 1. Architecture & Hard Constraints

- **Frontend (Vercel):** Static Vite SPA built with `VITE_API_BASE_URL` pointing to the HTTPS backend origin. Production builds abort automatically if `VITE_API_BASE_URL` is missing or points to `localhost` / `127.0.0.1`.
- **Backend (Render Docker + Persistent Disk):**
  - **Single-worker hard constraint (`--workers 1`, 1 instance):** PRAGYA stores mutable state (`users.json`, `revoked_tokens.json`, `upload_status.json`, `runtime_metrics.json`, uploaded PDFs, and FAISS index generations) on a single persistent disk (`PRAGYA_DATA_DIR=/var/data/pragya`) and maintains in-process locks, rate-limit buckets, and verified-answer caches. Do **not** scale horizontally or increase `--workers` without migrating state to an external DB + Redis.
  - **First-boot seed:** The Docker image ships a read-only copy of the active index generation (`gen_4`) and baseline state under `/app/seed_data` (`PRAGYA_SEED_DIR`). On first boot with an empty persistent disk, `backend/seed_bootstrap.py` copies those files into `PRAGYA_DATA_DIR` and verifies every file's SHA-256 checksum. Subsequent boots never overwrite `PRAGYA_DATA_DIR`.
- **Authentication & Cookies (Same-Parent-Domain `SameSite=Lax`):**
  - Session cookies use `HttpOnly`, `Secure` (in production), and `SameSite=Lax`.
  - Deploy the frontend and backend under the **same parent domain** (for example `https://app.example.gov.in` and `https://api.example.gov.in`) so `SameSite=Lax` cookies work natively without `SameSite=None` CSRF exposure.
- **Model Service (Remote Ollama):**
  - Both `qwen3-embedding:0.6b` (`1024`-d) and `qwen3:4b` run on a remotely reachable Ollama host behind HTTPS + Bearer authentication (`PRAGYA_OLLAMA_AUTH_TOKEN`).
  - Before switching to a new or remote embedding endpoint, run `python tools/check_embedding_compat.py --sample-size 50 --min-cosine 0.99 --run-retrieval-eval` to confirm vector compatibility against the active FAISS index.

---

## 2. Environment Variables (Names Only — Never Commit Secrets)

### Backend (Render)
| Variable | Required in Prod | Default | Purpose |
| --- | --- | --- | --- |
| `PRAGYA_ENV` | Yes | `production` | Enables strict startup checks, `Secure` cookies, registration lock |
| `PRAGYA_JWT_SECRET` | Yes | *(none; refuses boot)* | HMAC-SHA256 signing secret (generate >=32 random bytes) |
| `PRAGYA_CORS_ORIGINS` | Yes | *(refuses `*` or `localhost`)* | Comma-separated exact HTTPS frontend origin(s) |
| `PRAGYA_DATA_DIR` | Yes | `/var/data/pragya` | Persistent disk mount for all mutable state & FAISS generations |
| `PRAGYA_SEED_DIR` | Yes | `/app/seed_data` | Read-only image seed directory for first-boot copy |
| `PRAGYA_TRUSTED_PROXY_HOPS` | Yes | `1` | Rightmost proxy hops trusted for `X-Forwarded-For` rate limiting |
| `PRAGYA_ALLOW_REGISTRATION` | No | `false` (in prod) | Keeps public self-registration disabled in production |
| `PRAGYA_INCLUDE_DEMO_DOCS` | No | `false` (in prod) | Excludes synthetic demo brief from production retrieval |
| `PRAGYA_BOOTSTRAP_ADMIN_EMAIL` | Yes | *(empty)* | Initial administrator account email |
| `PRAGYA_BOOTSTRAP_ADMIN_PASSWORD` | Yes | *(empty)* | Initial administrator password (>=8 chars) |
| `OLLAMA_HOST` | Yes | `http://127.0.0.1:11434` | Remote HTTPS URL of the Ollama inference host |
| `PRAGYA_OLLAMA_AUTH_TOKEN` | Recommended | *(empty)* | Bearer token sent as `Authorization: Bearer ...` to `OLLAMA_HOST` |
| `PRAGYA_QWEN_MODEL` | No | `qwen3:4b` | Generation model name |
| `PRAGYA_EMBEDDING_MODEL` | No | `qwen3-embedding:0.6b` | Embedding model name (must match 1024-d index) |
| `PRAGYA_LLM_KEEP_ALIVE` | No | `30m` | Keeps generation model resident |
| `PRAGYA_EMBEDDING_KEEP_ALIVE` | No | `30m` | Keeps embedding model resident |
| `PRAGYA_LLM_PROVIDER` | No | `ollama` | Optional `openai_compat` (off by default) |
| `PRAGYA_EMBEDDING_PROVIDER` | No | `ollama` | Optional `openai_compat` (off by default) |
| `PRAGYA_OPENAI_BASE_URL` | Only if `openai_compat` | *(empty)* | Base URL for OpenAI-compatible provider |
| `PRAGYA_OPENAI_API_KEY` | Only if `openai_compat` | *(empty)* | API key for OpenAI-compatible provider |

### Frontend (Vercel)
| Variable | Required in Prod | Purpose |
| --- | --- | --- |
| `VITE_API_BASE_URL` | Yes | Exact HTTPS backend URL (e.g. `https://api.example.gov.in`); build fails if unset or localhost |

---

## 3. Provisioning & Pre-Flight Checklist

1. Provision remote GPU/CPU host running Ollama with `qwen3:4b` and `qwen3-embedding:0.6b` behind TLS + reverse-proxy Bearer auth.
2. Run embedding compatibility check from a workstation pointed at the remote `OLLAMA_HOST`:
   ```bash
   python tools/check_embedding_compat.py --sample-size 50 --min-cosine 0.99 --run-retrieval-eval
   ```
3. Configure custom DNS records under one parent domain (`app.<domain>` -> Vercel, `api.<domain>` -> Render).
4. Create Render service from `render.yaml` with the 5 GB persistent disk mounted at `/var/data/pragya` and populate all `sync: false` secrets.
5. Deploy Vercel frontend with `VITE_API_BASE_URL=https://api.<domain>` and set `PRAGYA_CORS_ORIGINS=https://app.<domain>` on Render.

---

## 4. Smoke Tests After Deployment

1. `GET https://api.<domain>/health` -> HTTP `200`, `index.status == "READY"`, `index.generation == 4`, `index.indexed_vectors == 848`.
2. `POST https://api.<domain>/ask` without cookie/token -> HTTP `401`.
3. `POST https://api.<domain>/auth/register` -> HTTP `403` (blocked in production).
4. Log in as bootstrap admin via `POST /auth/login` -> `Set-Cookie` has `HttpOnly; Secure; SameSite=Lax`.
5. Ask an English policy question (`POST /ask`) -> HTTP `200`, verified `displayed_claims`, repeat same question -> `< 1s` with `"cached": true`.
6. Ask a Hindi/Tamil question -> Pass 1 returns verified English claims, Pass 2 `POST /translate-claims` returns translated claims with `"Machine translation of the verified English claim"` label.

---

## 5. Backup & Index Rollback

- Periodically snapshot `/var/data/pragya` (covers `users.json`, `revoked_tokens.json`, `pdfs/`, and `index/generations/`).
- To roll back an index generation without deleting newer generations:
  ```bash
  python tools/rollback_index.py --index-dir /var/data/pragya/index --generation 3
  ```
- Restart the single backend worker after rollback so the in-process FAISS cache and answer cache reload cleanly.

---

## 6. Known Limitations

- **Single-worker / single-disk architecture:** Not horizontally scalable without migrating JSON state and FAISS storage.
- **CPU inference latency:** On CPU-only inference hosts, cold/warm generation takes ~30–45s (EN) and ~60–120s (HI/TA with Pass 2 translation). A GPU-backed remote Ollama host is recommended for public traffic.
- **Cross-lingual retrieval recall:** Measured on the 45-query dev set (`gen_4`, `0.50/0.40` thresholds), HI/TA/TE recall is lower than EN (`17/30` gold pass vs `1/15` unanswerable false-accept). Native-speaker held-out evaluation is required before production claims on Indic languages.
