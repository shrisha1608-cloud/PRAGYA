"""Local Ollama Qwen client with timeout, concurrency limits, and strict JSON mode."""

from __future__ import annotations

import logging
import threading
from typing import Optional

import ollama

from backend.config import (
    OLLAMA_HOST,
    OLLAMA_MAX_CONCURRENCY,
    OLLAMA_TIMEOUT_SECONDS,
    QWEN_MODEL,
)

logger = logging.getLogger("pragya.llm")

MODEL = QWEN_MODEL
_CLIENT: Optional[ollama.Client] = None
_CLIENT_LOCK = threading.Lock()
_CONCURRENCY_SEMAPHORE = threading.BoundedSemaphore(OLLAMA_MAX_CONCURRENCY)


class UpstreamLLMError(RuntimeError):
    """Raised when the local Ollama/Qwen runtime fails or times out."""


def get_client() -> ollama.Client:
    """Return a shared Ollama client configured with request timeout."""
    global _CLIENT
    if _CLIENT is not None:
        return _CLIENT
    with _CLIENT_LOCK:
        if _CLIENT is None:
            _CLIENT = ollama.Client(
                host=OLLAMA_HOST,
                timeout=OLLAMA_TIMEOUT_SECONDS,
            )
    return _CLIENT


def generate_response(
    prompt: str,
    *,
    format_json: bool = True,
    num_predict: int = 1000,
    num_ctx: int = 4096,
    timeout_seconds: Optional[float] = None,
) -> str:
    """
    Generate a response from the configured local Qwen model.

    Enforces concurrency limits, request timeouts, and disables thinking mode.
    """
    eff_timeout = float(timeout_seconds) if timeout_seconds is not None else OLLAMA_TIMEOUT_SECONDS
    acquired = _CONCURRENCY_SEMAPHORE.acquire(timeout=eff_timeout)
    if not acquired:
        raise UpstreamLLMError("Local LLM is busy; concurrency limit reached.")

    try:
        client = (
            ollama.Client(host=OLLAMA_HOST, timeout=eff_timeout)
            if timeout_seconds is not None
            else get_client()
        )
        kwargs = {
            "model": MODEL,
            "messages": [{"role": "user", "content": prompt}],
            "options": {
                "temperature": 0,
                "num_predict": num_predict,
                "num_ctx": num_ctx,
            },
            "think": False,
        }
        if format_json:
            kwargs["format"] = "json"

        response = client.chat(**kwargs)
        message = response.get("message", {}) if isinstance(response, dict) else getattr(response, "message", {})
        content = message.get("content", "") if isinstance(message, dict) else getattr(message, "content", "")

        if not content:
            raise UpstreamLLMError("Qwen returned an empty response.")

        return str(content)
    except UpstreamLLMError:
        raise
    except Exception as exc:
        logger.warning("Ollama generation error: %s", exc)
        raise UpstreamLLMError(f"Ollama generation failed: {exc}") from exc
    finally:
        _CONCURRENCY_SEMAPHORE.release()
