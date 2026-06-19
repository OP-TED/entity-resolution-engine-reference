"""Shared vector similarity utilities."""

import numpy as np


def cosine_similarity(a: list[float], b: list[float]) -> float:
    """Compute cosine similarity between two vectors using numpy.

    Returns a value in [0.0, 1.0] (clamped, negative cosine treated as 0).
    """
    va = np.asarray(a, dtype=np.float64)
    vb = np.asarray(b, dtype=np.float64)
    norm_a = np.linalg.norm(va)
    norm_b = np.linalg.norm(vb)
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    score = float(np.dot(va, vb) / (norm_a * norm_b))
    return max(0.0, min(1.0, score))


def cosine_similarity_precomputed(query_vec: np.ndarray, query_norm: float, b: list[float]) -> float:
    """Cosine similarity with pre-computed query vector and norm.

    Avoids repeated np.asarray + norm computation on the query side
    when comparing the same query against many targets.
    """
    if query_norm == 0.0:
        return 0.0
    vb = np.asarray(b, dtype=np.float64)
    norm_b = np.linalg.norm(vb)
    if norm_b == 0.0:
        return 0.0
    score = float(np.dot(query_vec, vb) / (query_norm * norm_b))
    return max(0.0, min(1.0, score))
