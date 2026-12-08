"""
Single shared, high-throughput embedding backend for PRAGYA.

Optimizations:
    * Creates the Ollama client and warms the embedding model ONCE per process.
    * Caps context window via options={"num_ctx": EMBEDDING_NUM_CTX} and
      truncate=True so 1,200-char chunks do not allocate a 4096-token KV cache.
    * Pipelines batches concurrently with ThreadPoolExecutor (EMBEDDING_WORKERS).
    * Content-addressed SHA-256 embedding cache (in-memory + optional disk
      persistence) so repeated queries and duplicate chunks return in <1 ms.
"""

from __future__ import annotations

import hashlib
import json
import os
import threading
import urllib.request
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Dict, List

import numpy as np
import ollama

from backend.config import (
    EMBEDDING_BATCH_SIZE,
    EMBEDDING_CACHE_ENABLED,
    EMBEDDING_DIMENSION,
    EMBEDDING_KEEP_ALIVE,
    EMBEDDING_MODEL as _CFG_EMBEDDING_MODEL,
    EMBEDDING_NUM_CTX,
    EMBEDDING_PROVIDER,
    EMBEDDING_WORKERS,
    INDEX_DIR,
    OLLAMA_AUTH_TOKEN,
    OLLAMA_HOST as _CFG_OLLAMA_HOST,
    OLLAMA_TIMEOUT_SECONDS,
    OPENAI_API_KEY,
    OPENAI_BASE_URL,
    QUERY_EMBED_CACHE_MAX_ENTRIES,
)

# ============================================================
# CONFIGURATION
# ============================================================

EMBEDDING_MODEL = _CFG_EMBEDDING_MODEL
OLLAMA_HOST = _CFG_OLLAMA_HOST
KEEP_ALIVE = EMBEDDING_KEEP_ALIVE
EXPECTED_DIMENSION = EMBEDDING_DIMENSION
BATCH_SIZE = EMBEDDING_BATCH_SIZE
NUM_CTX = EMBEDDING_NUM_CTX
MAX_WORKERS = EMBEDDING_WORKERS
CACHE_ENABLED = EMBEDDING_CACHE_ENABLED
CACHE_PATH = INDEX_DIR / "embedding_cache.npz"

# ============================================================
# PROCESS-WIDE SINGLETONS & CACHE
# ============================================================

_CLIENT = None
_CLIENT_LOCK = threading.Lock()

_MODEL_READY = False
_MODEL_LOCK = threading.Lock()

_CACHE_LOCK = threading.Lock()
_CACHE_LOADED = False
_CACHE_DIRTY = False
_EMBED_CACHE: Dict[str, np.ndarray] = {}

_QUERY_LRU_LOCK = threading.Lock()
_QUERY_LRU_CACHE: "OrderedDict[str, np.ndarray]" = OrderedDict()


def clear_query_embed_cache() -> None:
    """Clear the bounded in-memory query embedding LRU cache."""
    with _QUERY_LRU_LOCK:
        _QUERY_LRU_CACHE.clear()


def _cache_key(text: str) -> str:
    payload = f"{EMBEDDING_MODEL}::{text}".encode("utf-8", errors="ignore")
    return hashlib.sha256(payload).hexdigest()


def _load_disk_cache() -> None:
    global _CACHE_LOADED
    if _CACHE_LOADED or not CACHE_ENABLED:
        _CACHE_LOADED = True
        return
    with _CACHE_LOCK:
        if _CACHE_LOADED:
            return
        try:
            if CACHE_PATH.exists():
                data = np.load(str(CACHE_PATH), allow_pickle=False)
                keys = data["keys"]
                vecs = data["vectors"]
                if len(keys) == len(vecs) and vecs.ndim == 2 and vecs.shape[1] == EXPECTED_DIMENSION:
                    for k, v in zip(keys, vecs):
                        _EMBED_CACHE[str(k)] = np.asarray(v, dtype="float32")
        except Exception:
            pass
        _CACHE_LOADED = True


def _save_disk_cache() -> None:
    global _CACHE_DIRTY
    if not CACHE_ENABLED:
        return
    with _CACHE_LOCK:
        if not _CACHE_DIRTY or not _EMBED_CACHE:
            return
        try:
            CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
            keys = np.asarray(list(_EMBED_CACHE.keys()), dtype=str)
            vecs = np.asarray(list(_EMBED_CACHE.values()), dtype="float32")
            tmp = CACHE_PATH.with_name(f".{CACHE_PATH.stem}.{os.getpid()}.tmp.npz")
            np.savez_compressed(str(tmp), keys=keys, vectors=vecs)
            os.replace(tmp, CACHE_PATH)
            _CACHE_DIRTY = False
        except Exception:
            pass


def get_client():
    """Return the process-wide Ollama client (created once) with optional Bearer auth header."""
    global _CLIENT
    if _CLIENT is not None:
        return _CLIENT
    with _CLIENT_LOCK:
        if _CLIENT is None:
            kwargs: Dict = {"host": OLLAMA_HOST, "timeout": OLLAMA_TIMEOUT_SECONDS}
            if OLLAMA_AUTH_TOKEN:
                kwargs["headers"] = {"Authorization": f"Bearer {OLLAMA_AUTH_TOKEN}"}
            try:
                _CLIENT = ollama.Client(**kwargs)
            except TypeError:
                _CLIENT = ollama.Client(host=OLLAMA_HOST)
    return _CLIENT


def load_model(verbose=False):
    """Load / warm the embedding model once per process."""
    global _MODEL_READY
    if _MODEL_READY:
        return True
    with _MODEL_LOCK:
        if _MODEL_READY:
            return True
        client = get_client()
        if verbose:
            print(f"Loading embedding model once: {EMBEDDING_MODEL}", flush=True)
        try:
            client.embed(
                model=EMBEDDING_MODEL,
                input=["warmup"],
                keep_alive=KEEP_ALIVE,
                truncate=True,
                options={"num_ctx": NUM_CTX},
            )
        except TypeError:
            client.embed(
                model=EMBEDDING_MODEL,
                input=["warmup"],
                keep_alive=KEEP_ALIVE,
            )
        _MODEL_READY = True
        if verbose:
            print("Embedding model is resident and ready.", flush=True)
    return True


def reset_model_cache():
    """Force the next call to reload the client/model and clear in-memory cache."""
    global _CLIENT, _MODEL_READY, _CACHE_LOADED, _CACHE_DIRTY
    with _CLIENT_LOCK:
        _CLIENT = None
    with _MODEL_LOCK:
        _MODEL_READY = False
    with _CACHE_LOCK:
        _EMBED_CACHE.clear()
        _CACHE_LOADED = False
        _CACHE_DIRTY = False


# ============================================================
# RAW EMBEDDING CALL
# ============================================================

def _embed_request(texts: List[str]):
    """One provider request for a batch of texts with optimized context window."""
    if EMBEDDING_PROVIDER == "openai_compat":
        if not OPENAI_BASE_URL:
            raise RuntimeError("PRAGYA_OPENAI_BASE_URL is required when PRAGYA_EMBEDDING_PROVIDER=openai_compat.")
        url = f"{OPENAI_BASE_URL}/embeddings"
        payload = {"model": EMBEDDING_MODEL, "input": texts}
        headers = {"Content-Type": "application/json"}
        if OPENAI_API_KEY:
            headers["Authorization"] = f"Bearer {OPENAI_API_KEY}"
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=OLLAMA_TIMEOUT_SECONDS) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        data = sorted(body.get("data") or [], key=lambda d: d.get("index", 0))
        return [item["embedding"] for item in data]

    load_model()
    client = get_client()

    try:
        response = client.embed(
            model=EMBEDDING_MODEL,
            input=texts,
            keep_alive=KEEP_ALIVE,
            truncate=True,
            options={"num_ctx": NUM_CTX},
        )
    except TypeError:
        response = client.embed(
            model=EMBEDDING_MODEL,
            input=texts,
            keep_alive=KEEP_ALIVE,
        )

    if isinstance(response, dict):
        embeddings = response.get("embeddings")
    else:
        embeddings = getattr(response, "embeddings", None)

    if not embeddings:
        raise RuntimeError("Ollama returned no embeddings.")

    if len(embeddings) != len(texts):
        raise RuntimeError(
            "Ollama returned an incorrect number of embeddings. "
            f"Expected {len(texts)}, received {len(embeddings)}."
        )

    return embeddings


# ============================================================
# PUBLIC API
# ============================================================

def embed_texts(
    texts,
    batch_size=None,
    verbose=False,
    label="chunks",
):
    """
    Embed many texts using cached lookup + parallel batched Ollama requests.

    Returns:
        np.ndarray of shape (len(texts), EXPECTED_DIMENSION), float32.
    """
    global _CACHE_DIRTY
    if not texts:
        return np.empty((0, EXPECTED_DIMENSION), dtype="float32")

    if batch_size is None:
        batch_size = BATCH_SIZE
    batch_size = max(1, int(batch_size))

    _load_disk_cache()

    total = len(texts)
    result_vectors: List[np.ndarray | None] = [None] * total
    missing_indices: List[int] = []
    missing_texts: List[str] = []
    missing_keys: List[str] = []

    if CACHE_ENABLED:
        with _CACHE_LOCK:
            for idx, text in enumerate(texts):
                key = _cache_key(text)
                cached = _EMBED_CACHE.get(key)
                if cached is not None:
                    result_vectors[idx] = cached
                else:
                    missing_indices.append(idx)
                    missing_texts.append(text)
                    missing_keys.append(key)
    else:
        missing_indices = list(range(total))
        missing_texts = list(texts)

    if missing_texts:
        load_model(verbose=verbose)
        batches = [
            (start, missing_texts[start : start + batch_size])
            for start in range(0, len(missing_texts), batch_size)
        ]
        total_batches = len(batches)

        def _run_batch(batch_idx: int, batch_slice: List[str]):
            if verbose:
                s = batch_idx * batch_size + 1
                e = min((batch_idx + 1) * batch_size, len(missing_texts))
                print(
                    f"Embedding batch {batch_idx + 1}/{total_batches} "
                    f"({s}-{e}/{len(missing_texts)} new {label})",
                    flush=True,
                )
            return batch_idx, _embed_request(batch_slice)

        workers = min(max(1, MAX_WORKERS), total_batches)
        batch_outputs: Dict[int, list] = {}
        if workers == 1:
            for idx_b, (_, b_texts) in enumerate(batches):
                b_i, embs = _run_batch(idx_b, b_texts)
                batch_outputs[b_i] = embs
        else:
            with ThreadPoolExecutor(max_workers=workers) as pool:
                futures = [
                    pool.submit(_run_batch, idx_b, b_texts)
                    for idx_b, (_, b_texts) in enumerate(batches)
                ]
                for fut in futures:
                    b_i, embs = fut.result()
                    batch_outputs[b_i] = embs

        flat_new = []
        for idx_b in range(total_batches):
            flat_new.extend(batch_outputs[idx_b])

        new_matrix = np.asarray(flat_new, dtype="float32")
        if new_matrix.ndim != 2 or new_matrix.shape[0] != len(missing_texts):
            raise RuntimeError(f"Invalid embedding matrix shape: {new_matrix.shape}")
        if new_matrix.shape[1] != EXPECTED_DIMENSION:
            raise RuntimeError(
                f"Unexpected embedding dimension: {new_matrix.shape[1]}. Expected: {EXPECTED_DIMENSION}"
            )
        if not np.isfinite(new_matrix).all():
            raise RuntimeError("Embedding matrix contains NaN or infinite values.")

        for pos, vec in enumerate(new_matrix):
            orig_idx = missing_indices[pos]
            result_vectors[orig_idx] = vec
            if CACHE_ENABLED:
                with _CACHE_LOCK:
                    _EMBED_CACHE[missing_keys[pos]] = vec
                    _CACHE_DIRTY = True

        if CACHE_ENABLED and len(missing_texts) >= 4:
            _save_disk_cache()

    vectors = np.asarray(result_vectors, dtype="float32")
    if vectors.ndim != 2 or vectors.shape != (total, EXPECTED_DIMENSION):
        raise RuntimeError(f"Invalid final embedding matrix shape: {vectors.shape}")
    if not np.isfinite(vectors).all():
        raise RuntimeError("Embedding matrix contains NaN or infinite values.")
    return vectors


def embed_query(text: str) -> np.ndarray:
    """Embed a single query using the bounded in-memory LRU cache."""
    if QUERY_EMBED_CACHE_MAX_ENTRIES > 0:
        key = _cache_key(text)
        with _QUERY_LRU_LOCK:
            cached = _QUERY_LRU_CACHE.get(key)
            if cached is not None:
                _QUERY_LRU_CACHE.move_to_end(key)
                return cached.copy()
    vec = embed_texts([text])[0]
    if QUERY_EMBED_CACHE_MAX_ENTRIES > 0:
        with _QUERY_LRU_LOCK:
            _QUERY_LRU_CACHE[key] = vec.copy()
            _QUERY_LRU_CACHE.move_to_end(key)
            while len(_QUERY_LRU_CACHE) > QUERY_EMBED_CACHE_MAX_ENTRIES:
                _QUERY_LRU_CACHE.popitem(last=False)
    return vec


def embed_text(text):
    """Embed a single text (queries, claims) using the shared model + LRU cache."""
    return embed_query(text)
