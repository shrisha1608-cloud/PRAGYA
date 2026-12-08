"""
LLM client for PRAGYA with provider interface, keep_alive, concurrency limits, and strict JSON mode.

Default provider: Ollama (local or remote, with optional Bearer auth header).
Optional provider: OpenAI-compatible chat completions behind PRAGYA_LLM_PROVIDER=openai_compat.
"""

from __future__ import annotations

import json
import logging
import threading
import urllib.request
from typing import Dict, Optional

import ollama

from backend.config import (
    LLM_KEEP_ALIVE,
    LLM_PROVIDER,
    OLLAMA_AUTH_TOKEN,
    OLLAMA_HOST,
    OLLAMA_MAX_CONCURRENCY,
    OLLAMA_TIMEOUT_SECONDS,
    OPENAI_API_KEY,
    OPENAI_BASE_URL,
    QWEN_MODEL,
)

logger = logging.getLogger("pragya.llm")

MODEL = QWEN_MODEL
_CLIENT: Optional[ollama.Client] = None
_CLIENT_LOCK = threading.Lock()
_CONCURRENCY_SEMAPHORE = threading.BoundedSemaphore(OLLAMA_MAX_CONCURRENCY)
_MODEL_WARMED = False
_WARM_LOCK = threading.Lock()


class UpstreamLLMError(RuntimeError):
    """Raised when the configured LLM service fails or times out."""


def _ollama_headers() -> Optional[Dict[str, str]]:
    if OLLAMA_AUTH_TOKEN:
        return {"Authorization": f"Bearer {OLLAMA_AUTH_TOKEN}"}
    return None


def _build_ollama_client(timeout: float) -> ollama.Client:
    kwargs: Dict = {"host": OLLAMA_HOST, "timeout": timeout}
    headers = _ollama_headers()
    if headers:
        kwargs["headers"] = headers
    try:
        return ollama.Client(**kwargs)
    except TypeError:
        kwargs.pop("headers", None)
        return ollama.Client(**kwargs)


def get_client() -> ollama.Client:
    """Return a shared Ollama client configured with request timeout and optional auth header."""
    global _CLIENT
    if _CLIENT is not None:
        return _CLIENT
    with _CLIENT_LOCK:
        if _CLIENT is None:
            _CLIENT = _build_ollama_client(OLLAMA_TIMEOUT_SECONDS)
    return _CLIENT


def warm_model(verbose: bool = False) -> bool:
    """Warm the generation model once per process so it stays resident with keep_alive."""
    global _MODEL_WARMED
    if _MODEL_WARMED:
        return True
    if LLM_PROVIDER != "ollama":
        _MODEL_WARMED = True
        return True
    with _WARM_LOCK:
        if _MODEL_WARMED:
            return True
        try:
            client = get_client()
            client.chat(
                model=MODEL,
                messages=[{"role": "user", "content": "ok"}],
                options={"temperature": 0, "num_predict": 1, "num_ctx": 2048},
                keep_alive=LLM_KEEP_ALIVE,
                think=False,
            )
            _MODEL_WARMED = True
            if verbose:
                logger.info("Generation model warmed and resident: %s (keep_alive=%s)", MODEL, LLM_KEEP_ALIVE)
            return True
        except Exception as exc:
            logger.info("Generation model warmup deferred: %s", exc)
            return False


def _generate_openai_compat(
    prompt: str,
    *,
    format_json: bool,
    num_predict: int,
    timeout: float,
) -> str:
    if not OPENAI_BASE_URL:
        raise UpstreamLLMError("PRAGYA_OPENAI_BASE_URL is required when PRAGYA_LLM_PROVIDER=openai_compat.")
    url = f"{OPENAI_BASE_URL}/chat/completions"
    payload: Dict = {
        "model": MODEL,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0,
        "max_tokens": int(num_predict),
    }
    if format_json:
        payload["response_format"] = {"type": "json_object"}
    headers = {"Content-Type": "application/json"}
    if OPENAI_API_KEY:
        headers["Authorization"] = f"Bearer {OPENAI_API_KEY}"
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        body = json.loads(resp.read().decode("utf-8"))
    choices = body.get("choices") or []
    content = (choices[0].get("message") or {}).get("content", "") if choices else ""
    if not content:
        raise UpstreamLLMError("Model service returned an empty response.")
    return str(content)


def generate_response(
    prompt: str,
    *,
    format_json: bool = True,
    num_predict: int = 1000,
    num_ctx: int = 4096,
    timeout_seconds: Optional[float] = None,
) -> str:
    """
    Generate a response from the configured LLM provider.

    Enforces concurrency limits, request timeouts, keep_alive, and disables thinking mode.
    """
    eff_timeout = float(timeout_seconds) if timeout_seconds is not None else OLLAMA_TIMEOUT_SECONDS
    acquired = _CONCURRENCY_SEMAPHORE.acquire(timeout=eff_timeout)
    if not acquired:
        raise UpstreamLLMError("The AI model service is busy; concurrency limit reached.")

    try:
        if LLM_PROVIDER == "openai_compat":
            return _generate_openai_compat(
                prompt,
                format_json=format_json,
                num_predict=num_predict,
                timeout=eff_timeout,
            )

        client = (
            _build_ollama_client(eff_timeout)
            if timeout_seconds is not None
            else get_client()
        )
        kwargs: Dict = {
            "model": MODEL,
            "messages": [{"role": "user", "content": prompt}],
            "options": {
                "temperature": 0,
                "num_predict": num_predict,
                "num_ctx": num_ctx,
            },
            "keep_alive": LLM_KEEP_ALIVE,
            "think": False,
        }
        if format_json:
            kwargs["format"] = "json"

        response = client.chat(**kwargs)
        message = response.get("message", {}) if isinstance(response, dict) else getattr(response, "message", {})
        content = message.get("content", "") if isinstance(message, dict) else getattr(message, "content", "")

        if not content:
            raise UpstreamLLMError("Model service returned an empty response.")

        return str(content)
    except UpstreamLLMError:
        raise
    except Exception as exc:
        logger.warning("Model service generation error: %s", exc)
        raise UpstreamLLMError(f"Model service generation failed: {exc}") from exc
    finally:
        _CONCURRENCY_SEMAPHORE.release()
