"""HTTP boundary for the local, evidence-grounded PRAGYA runtime."""

from __future__ import annotations

import json
import os
import threading
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from urllib.error import URLError
from urllib.request import urlopen

from fastapi import (
    BackgroundTasks,
    Depends,
    FastAPI,
    File,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
    status,
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from backend.auth import (
    COOKIE_NAME,
    authenticate_user,
    bootstrap_users_from_env,
    create_access_token,
    get_current_user,
    has_any_users,
    register_user,
    require_admin,
    revoke_token,
)
from backend.config import (
    ALLOW_REGISTRATION,
    CORS_ORIGINS,
    DATA_DIR,
    EMBEDDING_MODEL,
    ENVIRONMENT,
    INDEX_DIR,  # noqa: F401 - monkeypatched by tests/test_backend_api.py
    JWT_TTL_SECONDS,
    MAX_UPLOAD_BYTES,
    OLLAMA_HOST,
    QWEN_MODEL,
    RATE_LIMIT_REQUESTS,
    RATE_LIMIT_WINDOW_SECONDS,
    SEED_DIR,
    TRUSTED_PROXY_HOPS,
    UPLOAD_DIR,
    configure_logging,
    validate_startup_config,
)
from backend.document_registry import get_document_meta
from backend.seed_bootstrap import ensure_seeded_data_dir
from backend.metrics_store import (
    get_live_metrics,
    get_offline_eval_report,
    record_ask_outcome,
    record_claim_validation,
    record_retrieval,
)
from backend.upload_store import (
    acquire_upload_slot,
    get_all_upload_states,
    release_upload_slot,
    resolve_versioned_filename,
    sanitize_pdf_filename,
    set_upload_state,
    validate_pdf_bytes,
)
from llm.qwen import UpstreamLLMError
from rag.evidence_validator import validate_claim as validate_evidence_claim
from rag.pdf_retriever import clear_index_cache, search_with_diagnostics
from reasoning.pragya_engine import analyze, translate_verified_claims

logger = configure_logging()


# ============================================================
# LIFESPAN
# ============================================================

@asynccontextmanager
async def lifespan(_app: FastAPI):
    for warning in validate_startup_config():
        logger.warning(warning)
    if SEED_DIR is not None:
        ensure_seeded_data_dir(seed_dir=SEED_DIR, data_dir=DATA_DIR)
    bootstrap_users_from_env()
    try:
        from rag.embedding_model import load_model
        load_model(verbose=False)
    except Exception:
        logger.info("Embedding model warmup deferred until model service is reachable.")
    try:
        from llm.qwen import warm_model
        warm_model(verbose=False)
    except Exception:
        logger.info("Generation model warmup deferred until model service is reachable.")
    yield


app = FastAPI(
    title="PRAGYA API",
    description="Local evidence-grounded public policy intelligence API",
    version="3.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)


# ============================================================
# RATE LIMITER MIDDLEWARE
# ============================================================

_RATE_LOCK = threading.Lock()
_RATE_BUCKETS: dict[str, deque[float]] = defaultdict(deque)


def _resolve_client_ip(request: Request) -> str:
    """
    Resolve client IP for rate limiting.
    Ignores X-Forwarded-For unless TRUSTED_PROXY_HOPS > 0, taking the rightmost
    untrusted hop so spoofed client-supplied X-Forwarded-For prefixes are ignored.
    """
    direct_ip = request.client.host if request.client else "unknown"
    hops = int(TRUSTED_PROXY_HOPS)
    if hops <= 0:
        return direct_ip
    xff = request.headers.get("x-forwarded-for", "")
    if not xff:
        return direct_ip
    chain = [part.strip() for part in xff.split(",") if part.strip()]
    if not chain:
        return direct_ip
    idx = max(0, len(chain) - hops)
    return chain[idx]


@app.middleware("http")
async def rate_limit_middleware(request: Request, call_next):
    if request.url.path in {"/health", "/auth/status"}:
        return await call_next(request)

    client_ip = _resolve_client_ip(request)
    now = time.monotonic()
    cutoff = now - RATE_LIMIT_WINDOW_SECONDS

    with _RATE_LOCK:
        bucket = _RATE_BUCKETS[client_ip]
        while bucket and bucket[0] < cutoff:
            bucket.popleft()
        if len(bucket) >= RATE_LIMIT_REQUESTS:
            return JSONResponse(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                content={"detail": "Too many requests. Please wait and retry."},
            )
        bucket.append(now)

    return await call_next(request)


# ============================================================
# REQUEST SCHEMAS
# ============================================================

class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    language: str = Field(default="en", max_length=16)


class TranslateClaimsRequest(BaseModel):
    answer_id: str = Field(min_length=8, max_length=64)
    lang: str = Field(min_length=2, max_length=16)


class ClaimRequest(BaseModel):
    claim: str = Field(min_length=1, max_length=4000)


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=256)
    remember: bool = True


class RegisterRequest(BaseModel):
    email: str = Field(min_length=5, max_length=254)
    password: str = Field(min_length=8, max_length=256)
    name: str = Field(default="", max_length=120)
    role: str = Field(default="user")


# ============================================================
# HELPERS
# ============================================================

def _public_error(error: Exception) -> str:
    """Keep internal tracebacks and secrets out of client responses."""
    message = str(error).lower()
    if "ollama" in message or "model service" in message or "connection" in message or "timeout" in message:
        return "The AI model service is currently unavailable. Please retry shortly."
    if "faiss" in message or "metadata" in message or "index" in message:
        return "The local evidence index is unavailable or inconsistent. Check or rebuild the evidence index and retry."
    return "PRAGYA could not complete this request. Please retry or check the system status."


def _metadata_documents() -> list[dict]:
    from rag.pdf_vector_store import _resolve_active_files

    _, metadata_path = _resolve_active_files()
    if not metadata_path.exists():
        return []
    try:
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []

    documents: dict[str, dict] = {}
    for item in metadata:
        source = item.get("source") or "Untitled document"
        document = documents.setdefault(
            source,
            {
                "id": source,
                "title": source,
                "type": "PDF",
                "department": "Evidence library",
                "pages": set(),
                "chunks": 0,
                "sections": set(),
                "status": "INDEXED",
                "updated_at": None,
            },
        )
        document["chunks"] += 1
        if item.get("page"):
            document["pages"].add(item["page"])
        if item.get("section"):
            document["sections"].add(item["section"])

    for document in documents.values():
        document["pages"] = len(document["pages"])
        document["sections"] = len(document["sections"])
        reg = get_document_meta(document["id"])
        document["title"] = reg["title"]
        document["doc_type"] = reg["doc_type"]
        document["publisher"] = reg["publisher"]
        document["official_url"] = reg["official_url"]
    return list(documents.values())


def _ollama_available() -> bool:
    try:
        with urlopen(f"{OLLAMA_HOST}/api/tags", timeout=1.5) as response:
            return response.status == 200
    except (OSError, URLError):
        return False


def _index_uploaded_document(filename: str) -> None:
    set_upload_state(
        filename,
        {
            "status": "PROCESSING",
            "error": None,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        },
    )
    try:
        from rag.pdf_vector_store import index_document

        result = index_document(filename)
        clear_index_cache()
        set_upload_state(
            filename,
            {
                "status": "INDEXED",
                "error": None,
                "chunks": result.get("added_vectors"),
                "start_vector_id": result.get("start_vector_id"),
                "end_vector_id": result.get("end_vector_id"),
                "total_vectors": result.get("total_vectors"),
                "generation": result.get("generation"),
                "updated_at": datetime.now(timezone.utc).isoformat(),
            },
        )
    except Exception as error:
        logger.error("Indexing failed for %s: %s", filename, error)
        set_upload_state(
            filename,
            {
                "status": "FAILED",
                "error": _public_error(error),
                "updated_at": datetime.now(timezone.utc).isoformat(),
            },
        )
    finally:
        release_upload_slot()


def _cookie_samesite() -> str:
    val = os.getenv("PRAGYA_COOKIE_SAMESITE", "lax").strip().lower()
    return val if val in {"lax", "strict", "none"} else "lax"


def _set_auth_cookie(response: Response, token: str, remember: bool) -> None:
    samesite = _cookie_samesite()
    response.set_cookie(
        key=COOKIE_NAME,
        value=token,
        httponly=True,
        samesite=samesite,
        secure=(ENVIRONMENT == "production" or samesite == "none"),
        max_age=JWT_TTL_SECONDS if remember else None,
        path="/",
    )


# ============================================================
# AUTH ENDPOINTS
# ============================================================

@app.get("/auth/status")
def auth_status():
    return {"has_users": has_any_users()}


@app.post("/auth/register", status_code=status.HTTP_201_CREATED)
def auth_register(payload: RegisterRequest, response: Response):
    env_mode = os.getenv("PRAGYA_ENV", ENVIRONMENT).strip().lower()
    allow_reg_env = os.getenv("PRAGYA_ALLOW_REGISTRATION")
    allow_reg = (
        allow_reg_env.strip().lower() in {"1", "true", "yes", "on"}
        if allow_reg_env is not None
        else (ALLOW_REGISTRATION if env_mode != "production" else False)
    )
    if env_mode == "production" and not allow_reg:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Public registration is disabled in production.",
        )
    try:
        user = register_user(
            email=payload.email,
            password=payload.password,
            name=payload.name,
            role=payload.role if payload.role in {"user", "admin"} else "user",
        )
    except FileExistsError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    token, exp = create_access_token(email=user["email"], role=user["role"], name=user["name"])
    _set_auth_cookie(response, token, remember=True)
    return {"success": True, "user": user, "access_token": token, "token_type": "bearer", "expires_at": exp}


@app.post("/auth/login")
def auth_login(payload: LoginRequest, response: Response):
    user = authenticate_user(payload.email, payload.password)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )
    token, exp = create_access_token(email=user["email"], role=user["role"], name=user["name"])
    _set_auth_cookie(response, token, remember=payload.remember)
    return {"success": True, "user": user, "access_token": token, "token_type": "bearer", "expires_at": exp}


@app.post("/auth/logout")
def auth_logout(response: Response, user: dict = Depends(get_current_user)):
    if user.get("jti") and user.get("exp"):
        revoke_token(user["jti"], int(user["exp"]))
    samesite = _cookie_samesite()
    response.delete_cookie(
        key=COOKIE_NAME,
        path="/",
        samesite=samesite,
        secure=(ENVIRONMENT == "production" or samesite == "none"),
    )
    return {"success": True}


@app.get("/auth/me")
def auth_me(user: dict = Depends(get_current_user)):
    return {
        "success": True,
        "user": {"email": user["email"], "name": user["name"], "role": user["role"]},
    }


# ============================================================
# HEALTH & DOCUMENT ENDPOINTS
# ============================================================

@app.get("/health")
def health():
    from rag.pdf_vector_store import get_index_health

    idx_health = get_index_health()
    vector_count = idx_health.get("indexed_vectors")
    index_status = idx_health.get("status", "INDEX_LOAD_ERROR")

    return {
        "status": "ok",
        "service": "PRAGYA API",
        "offline_first": True,
        "runtime": {
            "ollama": "AVAILABLE" if _ollama_available() else "UNAVAILABLE",
            "qwen_model": QWEN_MODEL,
            "embedding_model": EMBEDDING_MODEL,
            "evidence_index": "READY" if index_status == "READY" else "UNAVAILABLE",
            "evidence_index_status": index_status,
            "evidence_index_detail": idx_health.get("detail", ""),
            "indexed_vectors": vector_count,
            "indexed_documents": idx_health.get("indexed_documents"),
            "index_dimension": idx_health.get("dimension"),
            "index_generation": idx_health.get("generation"),
            "next_vector_id": vector_count,
        },
    }


@app.get("/documents")
def documents():
    indexed = _metadata_documents()
    by_id = {document["id"]: document for document in indexed}
    upload_states = get_all_upload_states()

    for filename, state in upload_states.items():
        if filename in by_id:
            by_id[filename]["updated_at"] = state.get("updated_at") or by_id[filename].get("updated_at")
            if state.get("status") in {"PROCESSING", "FAILED"}:
                by_id[filename]["status"] = state["status"]
                by_id[filename]["error"] = state.get("error")
        else:
            indexed.append({
                "id": filename,
                "title": filename,
                "type": "PDF",
                "department": "Uploaded",
                "pages": state.get("pages"),
                "chunks": state.get("chunks"),
                "sections": None,
                **state,
            })

    return {"success": True, "documents": indexed, "count": len(indexed)}


@app.get("/documents/{source}/page/{page}")
def get_document_page(source: str, page: int):
    """Return verified indexed passages for a specific document and page number."""
    if page < 1:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Page number must be >= 1.")

    from rag.pdf_vector_store import _resolve_active_files

    _, metadata_path = _resolve_active_files()
    if not metadata_path.exists():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No indexed documents available.")

    try:
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=_public_error(exc)) from exc

    matched = [
        {
            "chunk_id": item.get("chunk_id"),
            "section": item.get("section", ""),
            "page": item.get("page"),
            "pages": item.get("pages", [item.get("page")] if item.get("page") is not None else []),
            "text": item.get("text", ""),
        }
        for item in metadata
        if str(item.get("source", "")) == source
        and (item.get("page") == page or page in (item.get("pages") or []))
    ]
    if not matched:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No indexed passages found for '{source}' page {page}.",
        )

    matched.sort(key=lambda c: c.get("chunk_id") if isinstance(c.get("chunk_id"), int) else 0)
    return {
        "success": True,
        "source": source,
        "page": page,
        "chunk_count": len(matched),
        "chunks": matched,
        "full_text": "\n\n".join(c["text"] for c in matched if c.get("text")),
    }


@app.get("/metrics")
def system_metrics():
    """
    Return genuine live operational telemetry strictly separated from
    offline retrieval benchmark evaluation results.
    """
    from rag.pdf_vector_store import get_index_health

    idx_health = get_index_health()
    return {
        "success": True,
        "knowledge_base": {
            "status": idx_health.get("status", "INDEX_LOAD_ERROR"),
            "indexed_documents": idx_health.get("indexed_documents", 0),
            "indexed_vectors": idx_health.get("indexed_vectors", 0),
            "dimension": idx_health.get("dimension"),
            "generation": idx_health.get("generation"),
        },
        "live_operational": get_live_metrics(),
        "offline_evaluation": get_offline_eval_report(),
        "system_health": {
            "ollama": "AVAILABLE" if _ollama_available() else "UNAVAILABLE",
            "qwen_model": QWEN_MODEL,
            "embedding_model": EMBEDDING_MODEL,
        },
    }


@app.post("/documents/upload", status_code=status.HTTP_202_ACCEPTED)
async def upload_document(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    version_duplicate: bool = Query(default=False),
    _admin: dict = Depends(require_admin),
):
    try:
        filename = sanitize_pdf_filename(file.filename or "")
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    # Read bounded bytes to enforce MAX_UPLOAD_BYTES before touching disk
    chunks_buf = bytearray()
    chunk_size = 256 * 1024
    try:
        while True:
            chunk = await file.read(chunk_size)
            if not chunk:
                break
            chunks_buf.extend(chunk)
            if len(chunks_buf) > MAX_UPLOAD_BYTES:
                max_mb = MAX_UPLOAD_BYTES // (1024 * 1024)
                raise HTTPException(
                    status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                    detail=f"Uploaded PDF exceeds the maximum allowed size of {max_mb} MB.",
                )
    finally:
        await file.close()

    raw_bytes = bytes(chunks_buf)
    try:
        page_count = validate_pdf_bytes(raw_bytes)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    target_path = UPLOAD_DIR / filename
    if target_path.exists():
        if version_duplicate:
            filename = resolve_versioned_filename(UPLOAD_DIR, filename)
            target_path = UPLOAD_DIR / filename
        else:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"A document named '{filename}' already exists. Rename the file or pass version_duplicate=true.",
            )

    if not acquire_upload_slot(timeout=0.1):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many concurrent document uploads are currently indexing. Please retry shortly.",
        )

    tmp_path = UPLOAD_DIR / f".{filename}.{os.getpid()}.tmp"
    try:
        with open(tmp_path, "wb") as output:
            output.write(raw_bytes)
            output.flush()
            os.fsync(output.fileno())
        os.replace(tmp_path, target_path)
    except OSError as error:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        release_upload_slot()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="The document could not be stored locally.",
        ) from error

    state = set_upload_state(
        filename,
        {
            "status": "PROCESSING",
            "pages": page_count,
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "error": None,
        },
    )
    background_tasks.add_task(_index_uploaded_document, filename)
    return {"success": True, "document": {"id": filename, "title": filename, **state}}


@app.post("/admin/reindex")
def admin_reindex(_admin: dict = Depends(require_admin)):
    """Incrementally index any PDFs present in data/pdfs/ that are not yet indexed."""
    try:
        from rag.pdf_vector_store import build_pdf_index

        result = build_pdf_index()
        clear_index_cache()
        return {"success": True, "result": result}
    except Exception as error:
        logger.error("Admin reindex failed: %s", error)
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=_public_error(error)) from error


# ============================================================
# INTELLIGENCE ENDPOINTS
# ============================================================

@app.post("/ask")
def ask_pragya(request: AskRequest, user: dict = Depends(get_current_user)):
    question = request.question.strip()
    if not question:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Question cannot be empty.")

    started = time.perf_counter()
    try:
        result = analyze(question, language=request.language, user_id=user.get("email"))
    except UpstreamLLMError as error:
        logger.warning("Upstream LLM error on /ask: %s", error)
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=_public_error(error)) from error
    except Exception as error:
        logger.error("Internal error on /ask: %s", error)
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=_public_error(error)) from error

    if result.get("error"):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=result["error"])

    latency_ms = round((time.perf_counter() - started) * 1000, 1)
    try:
        record_ask_outcome(result, latency_ms)
    except Exception:
        logger.debug("Non-fatal metrics recording error on /ask")

    return {
        "success": True,
        "answer_id": result.get("answer_id"),
        "question": question,
        "abstained": bool(result.get("abstained", False)),
        "retrieval_status": result.get("retrieval_status", "OK"),
        "answer_text": result.get("answer_text", ""),
        "displayed_claims": result.get("displayed_claims", []),
        "withheld_claims": result.get("withheld_claims", []),
        "verification_summary": result.get("verification_summary"),
        "text_quality": result.get("text_quality"),
        "result": result,
        "evidence": result.get("evidence", []),
        "provenance": result.get("retrieved_sources", []),
        "status": result.get("overall_status", "UNSUPPORTED"),
        "metadata": {"latency_ms": latency_ms},
    }


@app.post("/translate-claims")
def translate_claims_endpoint(
    payload: TranslateClaimsRequest,
    user: dict = Depends(get_current_user),
):
    """Pass 2 (3E): Translate server-cached verified claims by answer_id (owner-bound)."""
    try:
        translated = translate_verified_claims(payload.answer_id, payload.lang, user_id=user.get("email"))
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return {"success": True, **translated}


@app.get("/search")
def search_documents(q: str = Query(default="", max_length=1000)):
    query = q.strip()
    if not query:
        return {"success": True, "query": query, "retrieval_status": "EMPTY_QUERY", "results": [], "count": 0}

    by_source = {document["id"]: document for document in _metadata_documents()}
    try:
        diag = search_with_diagnostics(query, top_k=8, enable_rewrite=False)
    except Exception as error:
        try:
            record_retrieval("ERROR", failed=True)
        except Exception:
            pass
        logger.error("Search failed: %s", error)
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=_public_error(error)) from error

    try:
        record_retrieval(diag["status"])
    except Exception:
        pass

    results = []
    for item in diag["results"]:
        source = item.get("source")
        doc = by_source.get(source, {})
        relevance = item.get("hybrid_score")
        results.append({
            "source": source,
            "type": doc.get("type", "PDF"),
            "department": doc.get("department", "Evidence library"),
            "page": item.get("page"),
            "section": item.get("section", ""),
            "chunk_id": item.get("chunk_id"),
            "passage": item.get("text", ""),
            "semantic_score": item.get("semantic_score"),
            "relevance": round(float(relevance), 4) if isinstance(relevance, (int, float)) else None,
        })

    return {
        "success": True,
        "query": query,
        "retrieval_status": diag["status"],
        "results": results,
        "count": len(results),
    }


@app.post("/validate-claim")
def validate_claim(request: ClaimRequest, _user: dict = Depends(get_current_user)):
    claim = request.claim.strip()
    if not claim:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Claim cannot be empty.")

    try:
        diag = search_with_diagnostics(claim, top_k=5, enable_rewrite=False)
        evidence = diag["results"]
        if diag["status"] in {"NO_INDEX", "NO_DOCUMENTS"}:
            return {
                "success": True,
                "claim": claim,
                "retrieval_status": diag["status"],
                "status": "UNSUPPORTED",
                "reason": "No indexed policy documents are available to validate this claim.",
                "strength": "NONE",
                "sources": [],
                "provenance": [],
            }
        if diag["status"] == "NO_RELEVANT_EVIDENCE" or not evidence:
            try:
                record_claim_validation("UNSUPPORTED")
            except Exception:
                pass
            return {
                "success": True,
                "claim": claim,
                "retrieval_status": "NO_RELEVANT_EVIDENCE",
                "status": "UNSUPPORTED",
                "reason": "No sufficiently relevant evidence was found in the indexed documents for this claim.",
                "strength": "NONE",
                "sources": [],
                "provenance": [],
            }
        validation = validate_evidence_claim(claim, evidence)
        try:
            record_claim_validation(validation["status"])
        except Exception:
            pass
    except Exception as error:
        logger.error("Claim validation failed: %s", error)
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=_public_error(error)) from error

    source_items = (
        validation.get("supporting_evidence")
        or validation.get("partial_evidence")
        or validation.get("contradicting_evidence")
        or evidence
    )
    sources = [
        {
            "source": item["source"],
            "page": item.get("page"),
            "section": item.get("section", ""),
            "chunk_id": item.get("chunk_id"),
            "finding": item.get("supporting_span") or item.get("text", ""),
            "text": item.get("text", ""),
        }
        for item in source_items
    ]
    return {
        "success": True,
        "claim": claim,
        "retrieval_status": diag["status"],
        "status": validation["status"],
        "reason": validation["reason"],
        "strength": validation["strength"],
        "sources": sources,
        "provenance": sources,
    }
