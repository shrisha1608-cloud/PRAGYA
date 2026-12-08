"""Centralized environment configuration and structured logging for PRAGYA."""

from __future__ import annotations

import logging
import os
import secrets
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[1]
ENV_PATH = PROJECT_ROOT / ".env"

# Load .env if present without overriding already-exported environment variables.
load_dotenv(dotenv_path=ENV_PATH, override=False)


def _get_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _get_int(name: str, default: int, minimum: int | None = None) -> int:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        value = default
    else:
        try:
            value = int(raw.strip())
        except ValueError as exc:
            raise ValueError(f"Invalid integer for {name}: {raw!r}") from exc
    if minimum is not None and value < minimum:
        raise ValueError(f"{name} must be >= {minimum}, got {value}")
    return value


def _get_float(name: str, default: float, minimum: float | None = None, maximum: float | None = None) -> float:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        value = default
    else:
        try:
            value = float(raw.strip())
        except ValueError as exc:
            raise ValueError(f"Invalid float for {name}: {raw!r}") from exc
    if minimum is not None and value < minimum:
        raise ValueError(f"{name} must be >= {minimum}, got {value}")
    if maximum is not None and value > maximum:
        raise ValueError(f"{name} must be <= {maximum}, got {value}")
    return value


def _get_csv(name: str, default: list[str]) -> list[str]:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return list(default)
    return [item.strip() for item in raw.split(",") if item.strip()]


# Paths (all mutable state lives under PRAGYA_DATA_DIR)
DATA_DIR = Path(os.getenv("PRAGYA_DATA_DIR", str(PROJECT_ROOT / "data")))
SEED_DIR = Path(os.getenv("PRAGYA_SEED_DIR").strip()) if os.getenv("PRAGYA_SEED_DIR", "").strip() else None
UPLOAD_DIR = DATA_DIR / "pdfs"
INDEX_DIR = DATA_DIR / "index"
STATE_DIR = DATA_DIR / "state"

# Model service / provider configuration (default: Ollama)
LLM_PROVIDER = os.getenv("PRAGYA_LLM_PROVIDER", "ollama").strip().lower()
EMBEDDING_PROVIDER = os.getenv("PRAGYA_EMBEDDING_PROVIDER", "ollama").strip().lower()
OLLAMA_HOST = os.getenv("OLLAMA_HOST", "http://127.0.0.1:11434").rstrip("/")
OLLAMA_AUTH_TOKEN = os.getenv("PRAGYA_OLLAMA_AUTH_TOKEN", "").strip()
OPENAI_BASE_URL = os.getenv("PRAGYA_OPENAI_BASE_URL", "").strip().rstrip("/")
OPENAI_API_KEY = os.getenv("PRAGYA_OPENAI_API_KEY", "").strip()
QWEN_MODEL = os.getenv("PRAGYA_QWEN_MODEL", "qwen3:4b")
LLM_KEEP_ALIVE = os.getenv("PRAGYA_LLM_KEEP_ALIVE", "30m")
EMBEDDING_MODEL = os.getenv("PRAGYA_EMBEDDING_MODEL", "qwen3-embedding:0.6b")
EMBEDDING_KEEP_ALIVE = os.getenv("PRAGYA_EMBEDDING_KEEP_ALIVE", "30m")
EMBEDDING_DIMENSION = _get_int("PRAGYA_EMBEDDING_DIMENSION", 1024, minimum=1)
EMBEDDING_BATCH_SIZE = _get_int("PRAGYA_EMBEDDING_BATCH_SIZE", 8, minimum=1)
EMBEDDING_WORKERS = _get_int("PRAGYA_EMBEDDING_WORKERS", 2, minimum=1)
EMBEDDING_NUM_CTX = _get_int("PRAGYA_EMBEDDING_NUM_CTX", 1024, minimum=128)
EMBEDDING_CACHE_ENABLED = _get_bool("PRAGYA_EMBEDDING_CACHE", True)
QUERY_EMBED_CACHE_MAX_ENTRIES = _get_int("PRAGYA_QUERY_EMBED_CACHE_MAX_ENTRIES", 256, minimum=0)
ANSWER_CACHE_MAX_ENTRIES = _get_int("PRAGYA_ANSWER_CACHE_MAX_ENTRIES", 128, minimum=0)
OLLAMA_TIMEOUT_SECONDS = _get_float("PRAGYA_OLLAMA_TIMEOUT_SECONDS", 120.0, minimum=1.0)
TRANSLATE_TIMEOUT_SECONDS = _get_float("PRAGYA_TRANSLATE_TIMEOUT_SECONDS", 60.0, minimum=1.0)
OLLAMA_MAX_CONCURRENCY = _get_int("PRAGYA_OLLAMA_MAX_CONCURRENCY", 2, minimum=1)
LLM_JSON_RETRIES = _get_int("PRAGYA_LLM_JSON_RETRIES", 2, minimum=0)

# Retrieval & validation configuration
ENABLE_QUERY_REWRITE = _get_bool("PRAGYA_ENABLE_QUERY_REWRITE", False)
MIN_SEMANTIC_SCORE = _get_float("PRAGYA_MIN_SEMANTIC_SCORE", 0.50, minimum=-1.0, maximum=1.0)
MIN_HYBRID_SCORE = _get_float("PRAGYA_MIN_HYBRID_SCORE", 0.40, minimum=-1.0, maximum=1.0)
ASK_TOP_K = _get_int("PRAGYA_ASK_TOP_K", 4, minimum=1)
ENABLE_LLM_ENTAILMENT = _get_bool("PRAGYA_ENABLE_LLM_ENTAILMENT", False)

# Upload & indexing limits
ALLOW_REINDEX = _get_bool("PRAGYA_ALLOW_REINDEX", False)
MAX_UPLOAD_SIZE_MB = _get_int("PRAGYA_MAX_UPLOAD_SIZE_MB", 25, minimum=1)
MAX_UPLOAD_BYTES = MAX_UPLOAD_SIZE_MB * 1024 * 1024
MAX_UPLOAD_PAGES = _get_int("PRAGYA_MAX_UPLOAD_PAGES", 1000, minimum=1)
MAX_CONCURRENT_UPLOADS = _get_int("PRAGYA_MAX_CONCURRENT_UPLOADS", 2, minimum=1)

# API security & networking
ENVIRONMENT = os.getenv("PRAGYA_ENV", "development").strip().lower()
CORS_ORIGINS = _get_csv(
    "PRAGYA_CORS_ORIGINS",
    ["http://localhost:5173", "http://127.0.0.1:5173"],
)
RATE_LIMIT_REQUESTS = _get_int("PRAGYA_RATE_LIMIT_REQUESTS", 60, minimum=1)
RATE_LIMIT_WINDOW_SECONDS = _get_int("PRAGYA_RATE_LIMIT_WINDOW_SECONDS", 60, minimum=1)
TRUSTED_PROXY_HOPS = _get_int("PRAGYA_TRUSTED_PROXY_HOPS", 0, minimum=0)
ALLOW_REGISTRATION = _get_bool("PRAGYA_ALLOW_REGISTRATION", ENVIRONMENT != "production")
BOOTSTRAP_ADMIN_EMAIL = os.getenv("PRAGYA_BOOTSTRAP_ADMIN_EMAIL", "").strip().lower()
LOG_LEVEL = os.getenv("PRAGYA_LOG_LEVEL", "INFO").strip().upper()

# Authentication
JWT_SECRET = os.getenv("PRAGYA_JWT_SECRET", "").strip()
if not JWT_SECRET:
    if ENVIRONMENT == "production":
        raise RuntimeError("PRAGYA_JWT_SECRET must be set when PRAGYA_ENV=production.")
    # Ephemeral secret for local dev/test runs when not configured.
    JWT_SECRET = secrets.token_urlsafe(32)

JWT_TTL_SECONDS = _get_int("PRAGYA_JWT_TTL_SECONDS", 3600 * 8, minimum=60)
AUTH_USERS_FILE = Path(os.getenv("PRAGYA_AUTH_USERS_FILE", str(STATE_DIR / "users.json")))
REVOKED_TOKENS_FILE = Path(os.getenv("PRAGYA_REVOKED_TOKENS_FILE", str(STATE_DIR / "revoked_tokens.json")))


def configure_logging() -> logging.Logger:
    """Configure structured logging once for the PRAGYA application."""
    root = logging.getLogger("pragya")
    if not root.handlers:
        handler = logging.StreamHandler()
        formatter = logging.Formatter(
            '{"time":"%(asctime)s","level":"%(levelname)s","logger":"%(name)s","message":"%(message)s"}'
        )
        handler.setFormatter(formatter)
        root.addHandler(handler)
    root.setLevel(getattr(logging, LOG_LEVEL, logging.INFO))
    return root


def validate_startup_config() -> list[str]:
    """Validate startup configuration and return any non-fatal warnings."""
    from urllib.parse import urlparse

    warnings: list[str] = []
    if not os.getenv("PRAGYA_JWT_SECRET"):
        warnings.append(
            "PRAGYA_JWT_SECRET is not set; using an ephemeral per-process secret (sessions will reset on restart)."
        )
    if ENVIRONMENT == "production":
        if "*" in CORS_ORIGINS:
            raise RuntimeError("Wildcard CORS origin '*' is not permitted in production.")
        for origin in CORS_ORIGINS:
            host = (urlparse(origin).hostname or "").lower()
            if host in {"localhost", "127.0.0.1", "0.0.0.0", "::1"} or "localhost" in origin.lower():
                raise RuntimeError(
                    f"Localhost CORS origin {origin!r} is not permitted when PRAGYA_ENV=production."
                )
    return warnings
