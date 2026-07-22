"""
Embedding Module
================

Configurable text embedding generation using Hugging Face sentence-transformer
models with a local file-system cache for repeated requests.

This module provides the vector embedding capability required by the Resolution
Engine's cosine similarity algorithm. Embeddings are generated lazily (model
loaded on first use) and cached to disk to avoid redundant computation during
development and testing cycles.

Features:
    - Lazy model loading to minimize startup time when embeddings are disabled
    - SHA-256 content-addressed file cache (one JSON file per unique text+model)
    - Graceful fallback to deterministic hash-based pseudo-embeddings when the
      sentence-transformers library is unavailable
    - Batch encoding support via ``embed_many``
    - Configurable model, device, normalization, and batch size

Usage:
    from ere.embedder import create_embedder, EmbeddingConfig

    config = EmbeddingConfig(enabled=True)
    embedder = create_embedder(config)

    vector = embedder.embed("Acme Corporation")
    print(len(vector))  # 384 for all-MiniLM-L6-v2

    vectors = embedder.embed_many(["Acme Corp", "Globex Inc"])

Dependencies:
    - sentence-transformers (optional): Provides the actual embedding model.
      This is an optional dependency because it pulls in PyTorch/ONNX which
      adds ~2GB to the environment. When absent, the fallback embedding is used.
    - pydantic: Configuration validation.

Architecture:
    Follows the **Lazy Initialization** pattern for the model and the
    **Content-Addressed Cache** pattern for embeddings. The cache key is
    a SHA-256 hash of (text, model_name, normalize_flag), ensuring cache
    invalidation when model or normalization settings change.
"""

import hashlib
import importlib
import json
import logging
import os
import threading
from pathlib import Path
from typing import Iterable

from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)


class EmbeddingConfig(BaseModel):
    """Configuration for the HuggingFaceEmbedder.

    Controls model selection, caching behavior, normalization, and device
    placement. All fields have sensible defaults for the all-MiniLM-L6-v2
    model commonly used in entity resolution research.

    Thread Safety:
        This is a pure data class and is safe to share across threads.
    """

    enabled: bool = Field(default=True, description="Enable embedding generation")
    model_name: str = Field(
        default="sentence-transformers/all-MiniLM-L6-v2",
        description="Hugging Face sentence-transformer model to use",
    )
    cache_dir: str = Field(
        default=".cache/embeddings",
        description="Directory used for local embedding cache files",
    )
    normalize_embeddings: bool = Field(
        default=True,
        description="Normalize vectors returned by the model",
    )
    batch_size: int = Field(default=32, ge=1, description="Batch size for encoding")
    device: str | None = Field(default=None, description="Device override: cpu/cuda")
    max_file_cache_entries: int = Field(default=50000, ge=0, description="Max files in embedding cache directory. 0=unlimited.")


class HuggingFaceEmbedder:
    """Generate and cache text embeddings using Hugging Face sentence-transformer models.

    Responsibilities:
        - Load and manage a sentence-transformer model (lazy initialization)
        - Compute text embeddings with configurable normalization
        - Cache embeddings in a two-tier cache: in-memory LRU + filesystem
        - Provide a deterministic fallback when the model library is unavailable

    Design Rationale:
        The embedder is separated from the ResolutionEngine to allow independent
        testing and to support the optional dependency pattern — the engine works
        with or without real embeddings.

    Thread Safety:
        The model is loaded lazily and stored as an instance attribute. Once loaded,
        sentence-transformer ``encode()`` is thread-safe for inference. The file cache
        uses atomic-write-safe paths (one file per key), so concurrent reads are safe
        but concurrent writes to the same key may race (acceptable for a cache).

    Example:
        >>> embedder = HuggingFaceEmbedder(EmbeddingConfig(enabled=True))
        >>> vec = embedder.embed("Acme Corporation")
        >>> len(vec)
        384
    """

    # In-memory LRU cache size (number of unique texts to keep in RAM).
    # At 384 dims × 4 bytes × 4096 entries ≈ 6 MB — negligible memory cost.
    _MEMORY_CACHE_SIZE = 4096

    def __init__(self, config: EmbeddingConfig | None = None):
        """Initialize the embedder with the given configuration.

        Args:
            config: Embedding configuration. If None, uses defaults
                (model=all-MiniLM-L6-v2, cache_dir=.cache/embeddings).
        """
        self.config = config or EmbeddingConfig()
        self._model = None
        self._model_lock = threading.Lock()
        # Two-tier cache: in-memory dict (bounded) sits in front of filesystem.
        # Keys are the same SHA-256 content-addressed hashes used for file cache.
        self._memory_cache: dict[str, list[float]] = {}
        self._cache_access_order: list[str] = []
        self._cache_lock = threading.Lock()
        self._write_count = 0

    @staticmethod
    def _cache_key(text: str, model_name: str, normalize_embeddings: bool) -> str:
        """Compute a content-addressed cache key for a (text, model, normalize) triple.

        Args:
            text: The input text to embed.
            model_name: The Hugging Face model identifier.
            normalize_embeddings: Whether normalization is applied.

        Returns:
            A 64-character hex SHA-256 digest string.
        """
        # Deterministic JSON serialization ensures identical inputs always
        # produce the same cache key regardless of Python dict ordering.
        payload = json.dumps(
            {"text": text, "model": model_name, "normalize": normalize_embeddings},
            sort_keys=True,
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    def _cache_path(self, text: str) -> Path:
        """Resolve the filesystem path where a cached embedding should be stored.

        The cache directory structure is:
            {cache_dir}/{model_name_safe}/{sha256_key}.json

        Args:
            text: The input text whose embedding is being cached.

        Returns:
            Absolute Path to the cache JSON file (may or may not exist yet).
        """
        cache_root = Path(self.config.cache_dir)
        cache_root.mkdir(parents=True, exist_ok=True)
        # Replace forward slashes in model name to create a valid directory name
        model_dir = cache_root / self.config.model_name.replace("/", "__")
        model_dir.mkdir(parents=True, exist_ok=True)
        return model_dir / f"{self._cache_key(text, self.config.model_name, self.config.normalize_embeddings)}.json"

    def _load_model(self):
        """Lazily load the sentence-transformer model on first use (thread-safe).

        Uses double-check locking to ensure only one thread loads the model
        while others wait. Once loaded, subsequent calls return immediately.

        Returns:
            The loaded SentenceTransformer model, or None if the library
            is not available or model loading fails.
        """
        if self._model is not None:
            return self._model

        with self._model_lock:
            # Double-check: another thread may have loaded while we waited
            if self._model is not None:
                return self._model

            try:
                sentence_transformers = importlib.import_module("sentence_transformers")
                model = sentence_transformers.SentenceTransformer(
                    self.config.model_name, device=self.config.device
                )
                logger.info("embedder-load_model loaded %s", self.config.model_name)
            except Exception as e:
                logger.warning("embedder-load_model FAILED: %s", e)
                model = None

            self._model = model
            return model

    def _fallback_embedding(self, text: str) -> list[float]:
        """Generate a deterministic pseudo-embedding when the real model is unavailable.

        Uses the first 32 bytes of the text's SHA-256 hash, mapped to [-1.0, 1.0].
        This produces a 32-dimensional vector that is consistent for the same input
        but NOT semantically meaningful — suitable only for testing pipeline flow.

        Args:
            text: The input text.

        Returns:
            A list of 32 floats in the range [-1.0, 1.0].
        """
        digest = hashlib.sha256(text.encode("utf-8")).digest()
        values = []
        # Map each byte to the [-1, 1] range for a normalized-ish vector
        for byte in digest[:32]:
            values.append((byte / 255.0) * 2.0 - 1.0)
        return [float(v) for v in values]

    def embed(self, text: str) -> list[float]:
        """Return a single embedding vector for the given text.

        Uses a two-tier cache: in-memory LRU (fast, bounded) and filesystem
        (persistent across restarts). On miss, generates the embedding via
        the model (or fallback) and stores in both caches.

        Args:
            text: The input text to embed.

        Returns:
            A list of floats representing the embedding vector.
            Returns an empty list if embeddings are disabled.

        Example:
            >>> embedder = HuggingFaceEmbedder(EmbeddingConfig(enabled=True))
            >>> vec = embedder.embed("Acme Corporation")
            >>> assert len(vec) > 0
        """
        if not self.config.enabled:
            return []

        cache_key = self._cache_key(text, self.config.model_name, self.config.normalize_embeddings)

        # Tier 1: In-memory LRU cache (no I/O, ~100ns lookup)
        if cache_key in self._memory_cache:
            return self._memory_cache[cache_key]

        # Tier 2: Filesystem cache (JSON read, ~1ms)
        cache_file = self._cache_path(text)
        if cache_file.exists():
            embedding = json.loads(cache_file.read_text("utf-8"))
            self._memory_cache_put(cache_key, embedding)
            return embedding

        # Cache miss: generate embedding
        logger.info("embedder-embed CACHE_MISS text=%.40s...", text)
        model = self._load_model()
        if model is not None:
            vector = model.encode(
                text,
                normalize_embeddings=self.config.normalize_embeddings,
                batch_size=self.config.batch_size,
                convert_to_numpy=True,
            )
            raw = vector.tolist() if hasattr(vector, "tolist") else list(vector)
            if raw and isinstance(raw[0], (list, tuple)):
                raw = raw[0]
            embedding = [float(v) for v in raw]
        else:
            embedding = self._fallback_embedding(text)

        # Store in both caches
        cache_file.write_text(json.dumps(embedding), encoding="utf-8")
        self._write_count += 1
        if self._write_count % 100 == 0:
            self._evict_old_cache_files()
        self._memory_cache_put(cache_key, embedding)
        return embedding

    def _memory_cache_put(self, key: str, value: list[float]) -> None:
        """Add an entry to the in-memory LRU cache, evicting oldest if full."""
        with self._cache_lock:
            if key in self._memory_cache:
                return
            if len(self._memory_cache) >= self._MEMORY_CACHE_SIZE:
                evict_key = self._cache_access_order.pop(0)
                self._memory_cache.pop(evict_key, None)
            self._memory_cache[key] = value
            self._cache_access_order.append(key)

    def _evict_old_cache_files(self) -> None:
        """Remove oldest cache files if directory exceeds max_file_cache_entries."""
        if self.config.max_file_cache_entries == 0:
            return
        cache_root = Path(self.config.cache_dir)
        if not cache_root.exists():
            return
        files = sorted(cache_root.rglob("*.json"), key=lambda f: f.stat().st_atime)
        excess = len(files) - self.config.max_file_cache_entries
        if excess > 0:
            for f in files[:excess]:
                f.unlink(missing_ok=True)
            logger.info("embedder-cache_eviction removed=%d remaining=%d", excess, len(files) - excess)

    def embed_many(self, texts: Iterable[str]) -> list[list[float]]:
        """Return embedding vectors for multiple texts using true batch encoding.

        Separates cached texts from uncached ones, batch-encodes only the misses
        in a single model call, then stores all results in both cache tiers.

        Args:
            texts: An iterable of input strings.

        Returns:
            A list of embedding vectors, one per input text (same order as input).
        """
        if not self.config.enabled:
            return [[] for _ in texts]

        text_list = list(texts)
        results: list[list[float] | None] = [None] * len(text_list)

        # Separate cache hits from misses
        uncached_indices: list[int] = []
        uncached_texts: list[str] = []

        for i, text in enumerate(text_list):
            cache_key = self._cache_key(text, self.config.model_name, self.config.normalize_embeddings)

            # Tier 1: memory cache
            if cache_key in self._memory_cache:
                results[i] = self._memory_cache[cache_key]
                continue

            # Tier 2: file cache
            cache_file = self._cache_path(text)
            if cache_file.exists():
                embedding = json.loads(cache_file.read_text("utf-8"))
                self._memory_cache_put(cache_key, embedding)
                results[i] = embedding
                continue

            # Cache miss — needs model inference
            uncached_indices.append(i)
            uncached_texts.append(text)

        # Batch encode all cache misses in one model call
        if uncached_texts:
            logger.info("embedder-embed_many batch_encode count=%d (cached=%d)", len(uncached_texts), len(text_list) - len(uncached_texts))
            model = self._load_model()

            if model is not None:
                vectors = model.encode(
                    uncached_texts,
                    normalize_embeddings=self.config.normalize_embeddings,
                    batch_size=self.config.batch_size,
                    convert_to_numpy=True,
                )
                for j, idx in enumerate(uncached_indices):
                    raw = vectors[j].tolist() if hasattr(vectors[j], "tolist") else list(vectors[j])
                    embedding = [float(v) for v in raw]

                    # Store in both caches
                    text = uncached_texts[j]
                    cache_key = self._cache_key(text, self.config.model_name, self.config.normalize_embeddings)
                    cache_file = self._cache_path(text)
                    cache_file.write_text(json.dumps(embedding), encoding="utf-8")
                    self._write_count += 1
                    if self._write_count % 100 == 0:
                        self._evict_old_cache_files()
                    self._memory_cache_put(cache_key, embedding)
                    results[idx] = embedding
            else:
                # Fallback: deterministic pseudo-embeddings
                for j, idx in enumerate(uncached_indices):
                    embedding = self._fallback_embedding(uncached_texts[j])
                    text = uncached_texts[j]
                    cache_key = self._cache_key(text, self.config.model_name, self.config.normalize_embeddings)
                    cache_file = self._cache_path(text)
                    cache_file.write_text(json.dumps(embedding), encoding="utf-8")
                    self._write_count += 1
                    if self._write_count % 100 == 0:
                        self._evict_old_cache_files()
                    self._memory_cache_put(cache_key, embedding)
                    results[idx] = embedding

        return results  # type: ignore[return-value]


def create_embedder(config: EmbeddingConfig | None = None) -> HuggingFaceEmbedder:
    """Factory function to create a configured HuggingFaceEmbedder instance.

    Args:
        config: Embedding configuration. If None, uses EmbeddingConfig defaults.

    Returns:
        A ready-to-use HuggingFaceEmbedder instance.

    Example:
        >>> embedder = create_embedder(EmbeddingConfig(enabled=True))
        >>> vec = embedder.embed("test")
    """
    return HuggingFaceEmbedder(config)
