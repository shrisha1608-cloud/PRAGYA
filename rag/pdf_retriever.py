"""
PRAGYA Hybrid PDF Retriever.

Features:
    * Thread-safe index loading synchronized with rag.pdf_vector_store._INDEX_LOCK.
    * Generation-aware caching so readers never see half-written index updates.
    * Configurable cosine-similarity and hybrid-score relevance thresholds.
    * Explicit distinction between NO_INDEX, NO_DOCUMENTS, and NO_RELEVANT_EVIDENCE.
    * Optional, cached query rewriting using PRAGYA_QWEN_MODEL with think=False
      and <think> stripping (disabled by default to avoid unnecessary LLM calls).
    * Unicode-aware lexical overlap (English, Hindi, Tamil, Telugu).
"""

from __future__ import annotations

import json
import logging
import re
from functools import lru_cache
from pathlib import Path
from typing import Dict, List, Optional

import faiss
import numpy as np

from backend.config import (
    EMBEDDING_MODEL as _CFG_EMBEDDING_MODEL,
    ENABLE_QUERY_REWRITE,
    MIN_HYBRID_SCORE,
    MIN_SEMANTIC_SCORE,
    QWEN_MODEL,
)
from rag.embedding_model import embed_text as shared_embed_text
from rag.evidence_validator import tokenize as unicode_tokenize
from rag.language_utils import detect_language, is_cross_document_query
from rag.pdf_vector_store import (
    INDEX_PATH as _STORE_INDEX_PATH,
    MANIFEST_PATH as _STORE_MANIFEST_PATH,
    METADATA_PATH as _STORE_METADATA_PATH,
    _resolve_active_files,
    get_index_lock,
)

logger = logging.getLogger("pragya.retriever")

# ============================================================
# CONFIGURATION
# ============================================================

PROJECT_ROOT = Path(__file__).resolve().parents[1]
INDEX_PATH = _STORE_INDEX_PATH
METADATA_PATH = _STORE_METADATA_PATH
MANIFEST_PATH = _STORE_MANIFEST_PATH

EMBEDDING_MODEL = _CFG_EMBEDDING_MODEL

SEMANTIC_TOP_K = 20
FINAL_TOP_K = 5

SEMANTIC_WEIGHT = 0.70
KEYWORD_WEIGHT = 0.30

_CACHE_LOCK = get_index_lock()
_CACHED_KEY = None
_CACHED_INDEX = None
_CACHED_METADATA = None


# ============================================================
# INDEX LOADING (SYNCHRONIZED)
# ============================================================

def _current_paths() -> tuple[Path, Path]:
    """
    Determine which index/metadata paths to load.

    Respects direct overrides of module globals (used in unit tests) as well as
    generation-based paths managed by rag.pdf_vector_store.
    """
    if INDEX_PATH != _STORE_INDEX_PATH or METADATA_PATH != _STORE_METADATA_PATH:
        return INDEX_PATH, METADATA_PATH
    return _resolve_active_files()


def _cache_signature(idx_path: Path, meta_path: Path):
    try:
        idx_stat = idx_path.stat()
        meta_stat = meta_path.stat()
        return (
            str(idx_path),
            idx_stat.st_mtime_ns,
            idx_stat.st_size,
            str(meta_path),
            meta_stat.st_mtime_ns,
            meta_stat.st_size,
        )
    except OSError:
        return None


def load_index():
    """Load the active FAISS index and metadata safely under the shared index lock."""
    global _CACHED_KEY, _CACHED_INDEX, _CACHED_METADATA

    with _CACHE_LOCK:
        idx_path, meta_path = _current_paths()
        if not idx_path.exists():
            raise FileNotFoundError(f"FAISS index not found: {idx_path}")
        if not meta_path.exists():
            raise FileNotFoundError(f"Metadata file not found: {meta_path}")

        sig = _cache_signature(idx_path, meta_path)
        if sig is not None and sig == _CACHED_KEY and _CACHED_INDEX is not None:
            return _CACHED_INDEX, _CACHED_METADATA

        index = faiss.read_index(str(idx_path))
        with open(meta_path, "r", encoding="utf-8") as file:
            metadata = json.load(file)

        if index.ntotal != len(metadata):
            raise RuntimeError(
                f"FAISS / metadata mismatch: FAISS={index.ntotal}, metadata={len(metadata)}"
            )

        _CACHED_KEY = sig
        _CACHED_INDEX = index
        _CACHED_METADATA = metadata
        return index, metadata


def clear_index_cache():
    """Clear the in-memory index cache so the next search loads the latest generation."""
    global _CACHED_KEY, _CACHED_INDEX, _CACHED_METADATA
    with _CACHE_LOCK:
        _CACHED_KEY = None
        _CACHED_INDEX = None
        _CACHED_METADATA = None


# ============================================================
# EMBEDDING & LEXICAL MATCHING
# ============================================================

def create_embedding(text: str) -> np.ndarray:
    vector = np.asarray(shared_embed_text(text), dtype="float32")
    if vector.ndim != 1:
        raise RuntimeError(f"Invalid embedding shape: {vector.shape}")
    norm = float(np.linalg.norm(vector))
    if norm == 0.0:
        raise RuntimeError("Embedding has zero norm.")
    return vector / norm


def tokenize(text: str) -> set[str]:
    return set(unicode_tokenize(text))


def keyword_overlap(query: str, document: str) -> float:
    query_words = tokenize(query)
    document_words = tokenize(document)
    if not query_words:
        return 0.0
    return len(query_words & document_words) / len(query_words)


# ============================================================
# OPTIONAL CACHED QUERY REWRITING
# ============================================================

_QUESTION_STARTERS = (
    "what ", "why ", "how ", "where ", "when ", "which ",
    "who ", "does ", "do ", "is ", "are ", "can ", "could ",
)


@lru_cache(maxsize=256)
def _rewrite_query_cached(query: str, model_name: str) -> str:
    """Rewrite a keyword query into a natural-language question via local Qwen (cached)."""
    from llm.qwen import generate_response

    prompt = (
        "Convert the following search query into ONE clear, natural-language question "
        "suitable for semantic search over government policy reports.\n"
        "Preserve the original meaning and important concepts. Do not add facts. "
        "Do not answer. Return ONLY the rewritten question.\n\n"
        f"Search query:\n{query}"
    )

    try:
        rewritten = generate_response(prompt, format_json=False, num_predict=80, num_ctx=1024)
        # Strip any <think>...</think> blocks so reasoning tokens never leak into embeddings.
        rewritten = re.sub(r"<think>.*?</think>", "", rewritten, flags=re.IGNORECASE | re.DOTALL)
        rewritten = rewritten.replace("\n", " ").strip()
        if len(rewritten) >= 2 and rewritten[0] == '"' and rewritten[-1] == '"':
            rewritten = rewritten[1:-1].strip()
        return rewritten if rewritten else query
    except Exception as exc:
        logger.debug("Query rewrite skipped due to error: %s", exc)
        return query


def generate_semantic_query(query: str, *, enable_rewrite: Optional[bool] = None) -> str:
    """
    Optionally rewrite a keyword-heavy query into a natural-language question.

    Disabled by default unless PRAGYA_ENABLE_QUERY_REWRITE=1 or enable_rewrite=True,
    preventing unnecessary LLM latency on /search and /validate-claim.
    """
    cleaned = query.strip()
    if not cleaned:
        return ""

    should_rewrite = ENABLE_QUERY_REWRITE if enable_rewrite is None else enable_rewrite
    if not should_rewrite:
        return cleaned

    if cleaned.lower().startswith(_QUESTION_STARTERS):
        return cleaned

    return _rewrite_query_cached(cleaned, QWEN_MODEL)


# ============================================================
# FAISS SEARCH
# ============================================================

def semantic_search(index, query: str, top_k: int) -> List[tuple[int, float]]:
    """
    Search FAISS IndexFlatIP using an L2-normalized query embedding.

    Scores returned by IndexFlatIP on L2-normalized vectors are cosine similarities
    in [-1.0, 1.0] (higher is more similar).
    """
    if index.ntotal == 0:
        return []
    vector = np.asarray([create_embedding(query)], dtype="float32")
    k = min(max(1, top_k), index.ntotal)
    scores, indices = index.search(vector, k)

    results = []
    for score, index_id in zip(scores[0], indices[0]):
        idx = int(index_id)
        if idx < 0:
            continue
        results.append((idx, float(score)))
    return results


def build_candidate_pool(index, original_query: str, semantic_query: str) -> Dict[int, Dict[str, float]]:
    original_results = semantic_search(index, original_query, SEMANTIC_TOP_K)
    candidates: Dict[int, Dict[str, float]] = {}

    for index_id, score in original_results:
        candidates[index_id] = {
            "original_similarity": score,
            "semantic_similarity": score if semantic_query == original_query else 0.0,
        }

    if semantic_query and semantic_query != original_query:
        semantic_results = semantic_search(index, semantic_query, SEMANTIC_TOP_K)
        for index_id, score in semantic_results:
            if index_id not in candidates:
                candidates[index_id] = {
                    "original_similarity": 0.0,
                    "semantic_similarity": score,
                }
            else:
                candidates[index_id]["semantic_similarity"] = score

    return candidates


# ============================================================
# DIAGNOSTIC SEARCH WITH RELEVANCE THRESHOLDS
# ============================================================

def search_with_diagnostics(
    query: str,
    *,
    top_k: int = FINAL_TOP_K,
    min_semantic_score: Optional[float] = None,
    min_hybrid_score: Optional[float] = None,
    enable_rewrite: Optional[bool] = None,
) -> Dict:
    """
    Run hybrid retrieval with configurable relevance thresholds and full diagnostics.

    Returns:
        {
            "status": "OK" | "EMPTY_QUERY" | "NO_INDEX" | "NO_DOCUMENTS" | "NO_RELEVANT_EVIDENCE",
            "results": [...],
            "filtered_out_count": int,
            "max_semantic_score": float | None,
            "max_hybrid_score": float | None,
        }
    """
    original_query = (query or "").strip()
    if not original_query:
        return {
            "status": "EMPTY_QUERY",
            "results": [],
            "filtered_out_count": 0,
            "max_semantic_score": None,
            "max_hybrid_score": None,
        }

    try:
        index, metadata = load_index()
    except FileNotFoundError:
        return {
            "status": "NO_INDEX",
            "results": [],
            "filtered_out_count": 0,
            "max_semantic_score": None,
            "max_hybrid_score": None,
        }

    if index.ntotal == 0 or not metadata:
        return {
            "status": "NO_DOCUMENTS",
            "results": [],
            "filtered_out_count": 0,
            "max_semantic_score": None,
            "max_hybrid_score": None,
        }

    sem_threshold = MIN_SEMANTIC_SCORE if min_semantic_score is None else float(min_semantic_score)
    hyb_threshold = MIN_HYBRID_SCORE if min_hybrid_score is None else float(min_hybrid_score)

    semantic_query = generate_semantic_query(original_query, enable_rewrite=enable_rewrite)
    candidate_pool = build_candidate_pool(index, original_query, semantic_query)

    lang_info = detect_language(original_query)
    cross_lingual_query = lang_info["non_latin_ratio"] >= 0.25
    wants_multi_doc = is_cross_document_query(original_query)

    all_scored: List[Dict] = []
    for index_id, scores in candidate_pool.items():
        if index_id >= len(metadata):
            continue
        item = metadata[index_id]
        text = item.get("text", "")

        semantic_score = max(scores["original_similarity"], scores["semantic_similarity"])
        keyword_score = max(
            keyword_overlap(original_query, text),
            keyword_overlap(semantic_query, text) if semantic_query != original_query else 0.0,
        )
        hybrid_score = SEMANTIC_WEIGHT * semantic_score + KEYWORD_WEIGHT * keyword_score
        # Do not penalize cross-script (HI/TA/TE -> EN) semantic matches by 30% for zero lexical overlap.
        if cross_lingual_query and keyword_score == 0.0:
            hybrid_score = max(hybrid_score, 0.90 * semantic_score)

        all_scored.append({
            "vector_id": item.get("vector_id", index_id),
            "source": item.get("source", ""),
            "page": item.get("page"),
            "pages": item.get("pages", []),
            "section": item.get("section", ""),
            "chunk_id": item.get("chunk_id"),
            "text": text,
            "semantic_score": round(semantic_score, 4),
            "keyword_score": round(keyword_score, 4),
            "hybrid_score": round(hybrid_score, 4),
            # Retained for backward compatibility with existing callers
            "distance": round(semantic_score, 4),
        })

    all_scored.sort(key=lambda r: r["hybrid_score"], reverse=True)
    max_sem = max((r["semantic_score"] for r in all_scored), default=None)
    max_hyb = max((r["hybrid_score"] for r in all_scored), default=None)

    relevant = [
        r for r in all_scored
        if r["semantic_score"] >= sem_threshold and r["hybrid_score"] >= hyb_threshold
    ]
    filtered_out = len(all_scored) - len(relevant)

    if not relevant:
        return {
            "status": "NO_RELEVANT_EVIDENCE",
            "results": [],
            "filtered_out_count": filtered_out,
            "max_semantic_score": max_sem,
            "max_hybrid_score": max_hyb,
            "query_language": lang_info["language"],
            "is_code_mixed": lang_info["is_code_mixed"],
        }

    # Phase 6: For cross-document / comparative queries, ensure diverse document representation
    # when multiple documents have relevant chunks passing thresholds.
    if wants_multi_doc and top_k >= 2:
        selected: List[Dict] = []
        seen_sources: set[str] = set()
        # First pass: take the highest-scoring chunk from each distinct relevant document
        for r in relevant:
            src = r.get("source", "")
            if src not in seen_sources:
                selected.append(r)
                seen_sources.add(src)
                if len(selected) >= top_k:
                    break
        # Second pass: fill remaining slots by hybrid_score
        if len(selected) < top_k:
            selected_ids = {(r.get("source"), r.get("chunk_id")) for r in selected}
            for r in relevant:
                key = (r.get("source"), r.get("chunk_id"))
                if key not in selected_ids:
                    selected.append(r)
                    selected_ids.add(key)
                    if len(selected) >= top_k:
                        break
        final_results = selected
    else:
        final_results = relevant[:top_k]

    return {
        "status": "OK",
        "results": final_results,
        "filtered_out_count": filtered_out,
        "max_semantic_score": max_sem,
        "max_hybrid_score": max_hyb,
        "query_language": lang_info["language"],
        "is_code_mixed": lang_info["is_code_mixed"],
        "distinct_documents": len({r.get("source") for r in final_results if r.get("source")}),
    }


def search(
    query: str,
    top_k: int = FINAL_TOP_K,
    *,
    min_semantic_score: Optional[float] = None,
    min_hybrid_score: Optional[float] = None,
    enable_rewrite: Optional[bool] = False,
) -> List[Dict]:
    """
    Backward-compatible search returning top_k relevant chunks.

    Raises FileNotFoundError when the index does not exist (preserving legacy
    caller expectations), and returns [] when no chunks pass relevance thresholds.
    """
    diag = search_with_diagnostics(
        query,
        top_k=top_k,
        min_semantic_score=min_semantic_score,
        min_hybrid_score=min_hybrid_score,
        enable_rewrite=enable_rewrite,
    )
    if diag["status"] == "NO_INDEX":
        raise FileNotFoundError(f"FAISS index not found: {_current_paths()[0]}")
    return diag["results"]
