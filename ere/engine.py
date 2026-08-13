"""
Resolution Engine Module
========================

Core clustering and similarity logic for entity resolution.
This module implements the algorithms that determine whether an entity mention
should join an existing cluster or form a new singleton cluster.

The engine is the heart of the ERE — it makes the clustering decisions.
Different implementations can swap in more sophisticated algorithms while
maintaining the same interface.

Features:
    - Pluggable similarity algorithms (cosine, Jaccard, Levenshtein)
    - Optional embedding-based semantic similarity via HuggingFaceEmbedder
    - Deterministic canonical ID generation from the entity identity triad
    - Advisory constraint support (proposed/excluded cluster IDs)
    - Stable, repeatable resolution for identical inputs

Usage:
    from ere.engine import ResolutionEngine, create_similarity_algorithm
    from ere.config import ClusteringConfig
    from ere.storage import InMemoryStorage

    storage = InMemoryStorage()
    config = ClusteringConfig(similarity_threshold=0.8)
    engine = ResolutionEngine(config, storage)
    result = engine.resolve(entity_mention)

Dependencies:
    - hashlib: Used for deterministic SHA-256 canonical ID generation.
    - ere.storage: Abstract StorageBackend and domain models.
    - ere.embedder (optional): Sentence embeddings for semantic similarity.

Architecture:
    Follows the **Strategy Pattern** for similarity algorithms and the
    **Engine-Authoritative** design principle: the ERE always decides
    cluster assignments regardless of advisory constraints.

Design Principles:
    - ERE is engine-authoritative: it decides cluster assignments
    - proposed_cluster_ids and excluded_cluster_ids are advisory only
    - The best candidate must be placed first in the response (ERS selects positionally)
    - Repeated identical requests must produce stable, identical results
"""

import hashlib
import json
import logging
import threading
import uuid
from abc import ABC, abstractmethod
from typing import TYPE_CHECKING

import numpy as np

from ere.config import ClusteringConfig
from ere.models import ClusterReference, EntityMention, EntityMentionIdentifier
from ere.similarity_utils import cosine_similarity
from ere.storage import Cluster, ClusterMember, StorageBackend, StoredEntity
from ere.blocking import compute_blocking_keys

if TYPE_CHECKING:
    from ere.embedder import HuggingFaceEmbedder
    from ere.property_extraction import PropertyExtractionPipeline

logger = logging.getLogger(__name__)


# ─── Similarity Interface ────────────────────────────────────────────────────


class SimilarityAlgorithm(ABC):
    """
    Abstract interface for computing similarity between entity contents.

    Implementations should return a float in [0.0, 1.0] where:
        - 0.0 = completely dissimilar
        - 1.0 = identical
    """

    @staticmethod
    def _normalize_score(score: float) -> float:
        """Clamp floating-point score drift into the valid [0.0, 1.0] range."""
        normalized = round(float(score), 12)
        if normalized < 0.0:
            return 0.0
        if normalized > 1.0:
            return 1.0
        return normalized

    @abstractmethod
    def compute(self, content_a: str, content_b: str) -> float:
        """
        Compute similarity between two entity content strings.

        Args:
            content_a: First entity content.
            content_b: Second entity content.

        Returns:
            Similarity score in [0.0, 1.0].
        """
        ...


class CosineSimilarity(SimilarityAlgorithm):
    """
    Simple character-level cosine similarity.

    This is a placeholder implementation. Production EREs should use
    domain-specific embeddings or feature extraction.
    """

    def compute(self, content_a: str, content_b: str) -> float:
        # Build character frequency vectors
        chars = set(content_a) | set(content_b)
        if not chars:
            return 1.0

        vec_a = [content_a.count(c) for c in chars]
        vec_b = [content_b.count(c) for c in chars]

        # Compute cosine similarity
        dot_product = sum(a * b for a, b in zip(vec_a, vec_b))
        magnitude_a = sum(a * a for a in vec_a) ** 0.5
        magnitude_b = sum(b * b for b in vec_b) ** 0.5

        if magnitude_a == 0 or magnitude_b == 0:
            return 0.0

        return self._normalize_score(dot_product / (magnitude_a * magnitude_b))


class JaccardSimilarity(SimilarityAlgorithm):
    """
    Token-level Jaccard similarity.

    Splits content into whitespace-delimited tokens and computes
    the intersection-over-union ratio.
    """

    def compute(self, content_a: str, content_b: str) -> float:
        tokens_a = set(content_a.lower().split())
        tokens_b = set(content_b.lower().split())

        if not tokens_a and not tokens_b:
            return 1.0

        intersection = tokens_a & tokens_b
        union = tokens_a | tokens_b

        return self._normalize_score(len(intersection) / len(union) if union else 0.0)


class LevenshteinSimilarity(SimilarityAlgorithm):
    """
    Normalized Levenshtein distance-based similarity.

    Returns 1 - (edit_distance / max_length), giving a similarity score.
    """

    def compute(self, content_a: str, content_b: str) -> float:
        if content_a == content_b:
            return 1.0

        len_a, len_b = len(content_a), len(content_b)
        if len_a == 0 or len_b == 0:
            return 0.0

        # Dynamic programming edit distance
        matrix = [[0] * (len_b + 1) for _ in range(len_a + 1)]
        for i in range(len_a + 1):
            matrix[i][0] = i
        for j in range(len_b + 1):
            matrix[0][j] = j

        for i in range(1, len_a + 1):
            for j in range(1, len_b + 1):
                cost = 0 if content_a[i - 1] == content_b[j - 1] else 1
                matrix[i][j] = min(
                    matrix[i - 1][j] + 1,
                    matrix[i][j - 1] + 1,
                    matrix[i - 1][j - 1] + cost,
                )

        distance = matrix[len_a][len_b]
        max_len = max(len_a, len_b)
        return self._normalize_score(1.0 - (distance / max_len))


# ─── Algorithm Factory ───────────────────────────────────────────────────────


def create_similarity_algorithm(name: str) -> SimilarityAlgorithm:
    """
    Create a similarity algorithm instance by name.

    Args:
        name: Algorithm name from configuration (cosine, jaccard, levenshtein).

    Returns:
        A SimilarityAlgorithm instance.

    Raises:
        ValueError: If the algorithm name is not recognized.
    """
    match name:
        case "cosine":
            return CosineSimilarity()
        case "jaccard":
            return JaccardSimilarity()
        case "levenshtein":
            return LevenshteinSimilarity()
        case _:
            raise ValueError(f"Unknown similarity algorithm: {name}")


# ─── Resolution Result ───────────────────────────────────────────────────────


class ResolutionResult:
    """
    The outcome of resolving an entity mention.

    Contains the ranked list of candidate clusters and the entity mention identifier
    for constructing the response message.
    """

    def __init__(
        self,
        entity_mention_id: EntityMentionIdentifier,
        candidates: list[ClusterReference],
    ):
        self.entity_mention_id = entity_mention_id
        self.candidates = candidates


# ─── Resolution Engine ───────────────────────────────────────────────────────


class ResolutionEngine:
    """
    Core entity resolution engine.

    Receives entity mentions, computes similarity against known clusters,
    and decides whether to assign the mention to an existing cluster or
    create a new singleton cluster.

    The engine respects advisory constraints (proposed/excluded cluster IDs)
    but is not obligated to honor them — it remains the ultimate authority
    for clustering decisions.
    """

    def __init__(
        self,
        config: ClusteringConfig,
        storage: StorageBackend,
        embedder: "HuggingFaceEmbedder | None" = None,
        property_pipelines: "dict[str, PropertyExtractionPipeline] | None" = None,
    ):
        """
        Initialize the resolution engine.

        Args:
            config: Clustering configuration parameters.
            storage: Backend for persisting clusters and entities.
            embedder: Optional embedder for generating and storing cluster embeddings.
            property_pipelines: Optional mapping from entity_type_uri to
                PropertyExtractionPipeline. When present, TTL content for
                matching entity types is processed through the pipeline
                instead of full-content embedding.
        """
        self._config = config
        self._storage = storage
        self._embedder = embedder
        self._property_pipelines = property_pipelines or {}
        self._similarity = create_similarity_algorithm(config.similarity_algorithm)
        # Per-entity-type locks to serialize singleton cluster creation
        self._singleton_locks: dict[str, threading.Lock] = {}
        self._singleton_locks_guard = threading.Lock()

    def resolve(
        self,
        entity_mention: EntityMention,
        proposed_cluster_ids: list[str] | None = None,
        excluded_cluster_ids: list[str] | None = None,
    ) -> ResolutionResult:
        """
        Resolve an entity mention against known clusters.

        This is the main entry point for resolution. The algorithm:
        1. Retrieve all clusters of the same entity type
        2. Compute similarity between the mention and each cluster representative
        3. Filter by excluded_cluster_ids (advisory)
        4. If best similarity >= threshold, assign to existing cluster
        5. Otherwise, create a new singleton cluster
        6. Return ranked candidates (best first)

        Args:
            entity_mention: The entity mention to resolve.
            proposed_cluster_ids: Advisory list of preferred clusters.
            excluded_cluster_ids: Advisory list of clusters to avoid.

        Returns:
            ResolutionResult with ranked candidate clusters.
        """
        entity_type = entity_mention.identifier.entity_type
        content = entity_mention.content
        excluded = set(excluded_cluster_ids or [])

        logger.info(
            "engine-resolve START src=%s req=%s type=%s content_type=%s content_len=%d",
            entity_mention.identifier.source_id,
            entity_mention.identifier.request_id,
            entity_type,
            entity_mention.content_type,
            len(content),
        )

        # ── Re-resolution detection ────────────────────────────────────────
        # If this entity was previously resolved (exists in storage), remove it
        # from its old cluster before re-resolving. This ensures clean cluster
        # membership when curators reject decisions and trigger re-evaluation.
        previous_entity = self._storage.get_entity(
            entity_mention.identifier.source_id,
            entity_mention.identifier.request_id,
            entity_type,
        )
        if previous_entity and previous_entity.cluster_id:
            logger.info(
                "engine-resolve RE_RESOLUTION detected, removing from old cluster=%.20s",
                previous_entity.cluster_id,
            )
            self._storage.remove_entity_from_cluster(
                previous_entity.cluster_id,
                previous_entity.source_id,
                previous_entity.request_id,
                previous_entity.entity_type,
            )

        # Generate embedding — use property pipeline for TTL content if available
        embedding = None
        parsed_representation = None
        if (
            entity_mention.content_type == "text/turtle"
            and entity_type in self._property_pipelines
        ):
            logger.info("engine-resolve PIPELINE_ROUTE entity_type=%s", entity_type)
            pipeline = self._property_pipelines[entity_type]
            extraction_result = pipeline.extract_and_embed(content)
            if extraction_result is None:
                # Fallback: pipeline returned None (no properties extracted)
                logger.info(
                    "engine-resolve PIPELINE_FALLBACK src=%s req=%s (no properties extracted)",
                    entity_mention.identifier.source_id,
                    entity_mention.identifier.request_id,
                )
                embedding = self._embedder.embed(content) if self._embedder else None
            else:
                embedding = extraction_result.embedding
                parsed_representation = extraction_result.parsed_representation
                logger.info("engine-resolve PIPELINE_OK dim=%d", len(embedding))
        else:
            # Non-TTL content or no pipeline configured: use full-content embedding
            if self._embedder:
                logger.info("engine-resolve FULL_CONTENT_EMBED content_type=%s", entity_mention.content_type)
            embedding = self._embedder.embed(content) if self._embedder else None

        # Compute similarity against each cluster.
        # Strategy: If the storage backend supports vector search (e.g., MongoDB
        # with mongot), delegate the similarity query to the database. Otherwise
        # fall back to the Python-side loop for InMemory/Postgres backends.
        scored_clusters: list[tuple[Cluster, float]] = []

        # Q4: Compute blocking keys for the incoming entity
        entity_blocking_keys = compute_blocking_keys(parsed_representation)
        blocking_enabled = self._config.blocking_enabled

        if embedding:
            # Try storage-level vector search first (O(log n) with ANN index)
            vector_results = self._storage.find_similar_clusters(
                embedding=embedding,
                entity_type=entity_type,
                limit=self._config.max_candidates + len(excluded),
                exclude_ids=list(excluded) if excluded else None,
            )

            if vector_results:
                # Vector search returned results — no need to fetch full cluster documents.
                # We only need cluster_id and score for the candidate list.
                for cluster_id, score in vector_results:
                    if cluster_id in excluded:
                        continue
                    if score >= self._config.confidence_threshold:
                        # Use a lightweight Cluster with just the ID for candidate building
                        cluster = Cluster(
                            cluster_id=cluster_id,
                            entity_type=entity_type,
                        )
                        scored_clusters.append((cluster, score))

                logger.info(
                    "engine-resolve SIMILARITY method=vector_search clusters_found=%d best=%.4f",
                    len(scored_clusters),
                    scored_clusters[0][1] if scored_clusters else 0.0,
                )
            else:
                # Fallback: Python-side loop (InMemory backend or empty vector search)
                # Q4: Apply blocking pre-filter if enabled and keys available
                if blocking_enabled and entity_blocking_keys:
                    existing_clusters = self._storage.find_clusters_by_blocking_keys(
                        entity_blocking_keys, entity_type
                    )
                    logger.info(
                        "engine-resolve BLOCKING_FILTER keys=%s clusters_after_filter=%d",
                        entity_blocking_keys, len(existing_clusters),
                    )
                else:
                    existing_clusters = self._storage.get_all_clusters(entity_type=entity_type)
                scored_clusters = self._compute_similarity_loop(
                    existing_clusters, excluded, embedding, content
                )
        else:
            # No embedding available — use text-based similarity
            # Q4: Apply blocking pre-filter if enabled and keys available
            if blocking_enabled and entity_blocking_keys:
                existing_clusters = self._storage.find_clusters_by_blocking_keys(
                    entity_blocking_keys, entity_type
                )
                logger.info(
                    "engine-resolve BLOCKING_FILTER keys=%s clusters_after_filter=%d",
                    entity_blocking_keys, len(existing_clusters),
                )
            else:
                existing_clusters = self._storage.get_all_clusters(entity_type=entity_type)
            scored_clusters = self._compute_similarity_loop(
                existing_clusters, excluded, embedding, content
            )

        # Sort by similarity descending (best match first)
        scored_clusters.sort(key=lambda x: x[1], reverse=True)

        # Q1/Q6: Apply identifier-based score adjustments
        if scored_clusters and parsed_representation:
            try:
                entity_properties = json.loads(parsed_representation)
            except (json.JSONDecodeError, TypeError):
                entity_properties = None
            if entity_properties:
                scored_clusters = self._apply_identifier_adjustments(scored_clusters, entity_properties)
                # Re-sort after adjustment
                scored_clusters.sort(key=lambda x: x[1], reverse=True)

        logger.info(
            "engine-resolve SIMILARITY clusters_checked=%d above_threshold=%d best=%.4f",
            len(scored_clusters),
            sum(1 for _, s in scored_clusters if s >= self._config.similarity_threshold),
            scored_clusters[0][1] if scored_clusters else 0.0,
        )

        # Determine if best match exceeds the clustering threshold
        candidates: list[ClusterReference] = []

        if scored_clusters and scored_clusters[0][1] >= self._config.similarity_threshold:
            # Assign to existing cluster(s)
            best_cluster, best_score = scored_clusters[0]
            logger.info("engine-resolve ASSIGN_TO_CLUSTER id=%.20s score=%.4f", best_cluster.cluster_id, best_score)

            # Add entity to the best cluster
            stored_entity = StoredEntity(
                source_id=entity_mention.identifier.source_id,
                request_id=entity_mention.identifier.request_id,
                entity_type=entity_type,
                content=content,
                content_type=entity_mention.content_type,
                cluster_id=best_cluster.cluster_id,
                parsed_representation=parsed_representation,
                embedding=embedding,
            )
            self._storage.store_entity(stored_entity)

            # Persist the new member with its scores against the representative
            self._storage.add_entity_to_cluster(
                best_cluster.cluster_id,
                stored_entity,
                similarity_score=best_score,
                confidence_score=best_score,
            )

            # Q7: Consider updating representative if new entity is more complete
            if parsed_representation:
                try:
                    entity_props = json.loads(parsed_representation)
                except (json.JSONDecodeError, TypeError):
                    entity_props = None
                if entity_props:
                    self._maybe_update_representative(
                        best_cluster.cluster_id, stored_entity, best_score, entity_props
                    )

            # Build candidate list (up to max_candidates)
            for cluster, score in scored_clusters[: self._config.max_candidates]:
                candidates.append(
                    ClusterReference(
                        cluster_id=cluster.cluster_id,
                        confidence_score=score,
                        similarity_score=score,
                    )
                )
        else:
            # No sufficient match — create a new singleton cluster.
            # Use a distributed lock to prevent concurrent workers from creating
            # duplicate singletons for identical entities. Only one worker at a
            # time can create a new cluster for this entity_type.

            # Final dedup check: brute-force scan to catch clusters created by
            # other workers that aren't yet in the vector search index.
            if embedding:
                all_clusters = self._storage.get_all_clusters(entity_type=entity_type)
                if all_clusters:
                    dedup_results = self._compute_similarity_loop(
                        all_clusters, excluded, embedding, content
                    )
                    dedup_results.sort(key=lambda x: x[1], reverse=True)
                    if dedup_results and dedup_results[0][1] >= self._config.similarity_threshold:
                        best_cluster, best_score = dedup_results[0]
                        logger.info(
                            "engine-resolve DEDUP_CATCH cluster=%.20s score=%.4f",
                            best_cluster.cluster_id, best_score,
                        )
                        stored_entity = StoredEntity(
                            source_id=entity_mention.identifier.source_id,
                            request_id=entity_mention.identifier.request_id,
                            entity_type=entity_type,
                            content=content,
                            content_type=entity_mention.content_type,
                            cluster_id=best_cluster.cluster_id,
                            parsed_representation=parsed_representation,
                            embedding=embedding,
                        )
                        self._storage.store_entity(stored_entity)
                        self._storage.add_entity_to_cluster(
                            best_cluster.cluster_id, stored_entity,
                            similarity_score=best_score, confidence_score=best_score,
                        )
                        candidates.append(
                            ClusterReference(
                                cluster_id=best_cluster.cluster_id,
                                confidence_score=best_score,
                                similarity_score=best_score,
                            )
                        )
                        logger.info(
                            "Resolved entity %s/%s — %d candidate(s), primary: %s",
                            entity_mention.identifier.source_id,
                            entity_mention.identifier.request_id,
                            len(candidates),
                            candidates[0].cluster_id if candidates else "none",
                        )
                        return ResolutionResult(
                            entity_mention_id=entity_mention.identifier,
                            candidates=candidates,
                        )

            # Acquire a blocking lock to serialize singleton creation per entity_type.
            # This prevents N workers from all creating singletons simultaneously.
            # After acquiring, re-check if another worker already created a matching cluster.
            self._acquire_singleton_lock(entity_type)

            # Post-lock check: another worker may have created a cluster while we waited
            if embedding:
                all_clusters = self._storage.get_all_clusters(entity_type=entity_type)
                if all_clusters:
                    post_lock_results = self._compute_similarity_loop(
                        all_clusters, excluded, embedding, content
                    )
                    post_lock_results.sort(key=lambda x: x[1], reverse=True)
                    if post_lock_results and post_lock_results[0][1] >= self._config.similarity_threshold:
                        best_cluster, best_score = post_lock_results[0]
                        logger.info(
                            "engine-resolve POST_LOCK_MATCH cluster=%.20s score=%.4f",
                            best_cluster.cluster_id, best_score,
                        )
                        stored_entity = StoredEntity(
                            source_id=entity_mention.identifier.source_id,
                            request_id=entity_mention.identifier.request_id,
                            entity_type=entity_type,
                            content=content,
                            content_type=entity_mention.content_type,
                            cluster_id=best_cluster.cluster_id,
                            parsed_representation=parsed_representation,
                            embedding=embedding,
                        )
                        self._storage.store_entity(stored_entity)
                        self._storage.add_entity_to_cluster(
                            best_cluster.cluster_id, stored_entity,
                            similarity_score=best_score, confidence_score=best_score,
                        )
                        self._release_singleton_lock(entity_type)
                        candidates.append(
                            ClusterReference(
                                cluster_id=best_cluster.cluster_id,
                                confidence_score=best_score,
                                similarity_score=best_score,
                            )
                        )
                        logger.info(
                            "Resolved entity %s/%s — %d candidate(s), primary: %s",
                            entity_mention.identifier.source_id,
                            entity_mention.identifier.request_id,
                            len(candidates),
                            candidates[0].cluster_id if candidates else "none",
                        )
                        return ResolutionResult(
                            entity_mention_id=entity_mention.identifier,
                            candidates=candidates,
                        )

            new_cluster_id = self._compute_canonical_id(entity_mention.identifier)
            logger.info("engine-resolve NEW_SINGLETON id=%.20s", new_cluster_id)

            # Check proposed clusters — if one is suggested and matches the canonical ID pattern,
            # use it (this supports the timeout/re-request flow)
            if proposed_cluster_ids and len(proposed_cluster_ids) == 1:
                new_cluster_id = proposed_cluster_ids[0]

            # If the canonical (or proposed) ID is in the excluded set, generate
            # an alternative ID. This handles the re-resolution flow where a curator
            # rejected the previous cluster assignment and the ERS re-submits with
            # that cluster excluded — we must not recreate/reuse the same cluster.
            if new_cluster_id in excluded:
                new_cluster_id = hashlib.sha256(
                    f"{entity_mention.identifier.source_id}{entity_mention.identifier.request_id}"
                    f"{entity_mention.identifier.entity_type}{uuid.uuid4().hex}".encode()
                ).hexdigest()
                logger.info(
                    "engine-resolve EXCLUDED_CANONICAL_ID generating alternative id=%.20s",
                    new_cluster_id,
                )

            stored_entity = StoredEntity(
                source_id=entity_mention.identifier.source_id,
                request_id=entity_mention.identifier.request_id,
                entity_type=entity_type,
                content=content,
                content_type=entity_mention.content_type,
                cluster_id=new_cluster_id,
                parsed_representation=parsed_representation,
                embedding=embedding,
            )
            self._storage.store_entity(stored_entity)

            # Check if the cluster already exists (re-resolution of the same entity
            # produces the same deterministic canonical ID)
            existing = self._storage.get_cluster(new_cluster_id)
            if existing:
                logger.info("engine-resolve REUSE_EXISTING_SINGLETON id=%.20s", new_cluster_id)
                self._storage.add_entity_to_cluster(
                    new_cluster_id, stored_entity,
                    similarity_score=1.0, confidence_score=1.0,
                )
                # Ensure the cluster has an embedding for $vectorSearch
                if embedding and not existing.embedding:
                    self._storage.store_cluster_embedding(new_cluster_id, embedding)
            else:
                # The founding entity is the representative (score 1.0 against itself)
                founder_member = ClusterMember(
                    source_id=entity_mention.identifier.source_id,
                    request_id=entity_mention.identifier.request_id,
                    entity_type=entity_type,
                    similarity_score=1.0,
                    confidence_score=1.0,
                )

                new_cluster = Cluster(
                    cluster_id=new_cluster_id,
                    entity_type=entity_type,
                    members=[founder_member],
                    representative_content=content,
                    representative_source_id=entity_mention.identifier.source_id,
                    representative_request_id=entity_mention.identifier.request_id,
                    embedding=embedding,
                    blocking_keys=compute_blocking_keys(parsed_representation),
                )
                try:
                    self._storage.create_cluster(new_cluster)
                except (ValueError, Exception) as e:
                    # Race condition: another worker created this cluster between
                    # our get_cluster check and create_cluster call. Reuse it.
                    if "duplicate" in str(e).lower() or "11000" in str(e):
                        logger.info("engine-resolve RACE_CONDITION cluster=%.20s already created by another worker", new_cluster_id)
                        self._storage.add_entity_to_cluster(
                            new_cluster_id, stored_entity,
                            similarity_score=1.0, confidence_score=1.0,
                        )
                    else:
                        raise

            candidates.append(
                ClusterReference(
                    cluster_id=new_cluster_id,
                    confidence_score=1.0,
                    similarity_score=1.0,
                )
            )

            # Also include any near-misses as secondary candidates
            for cluster, score in scored_clusters[: self._config.max_candidates - 1]:
                candidates.append(
                    ClusterReference(
                        cluster_id=cluster.cluster_id,
                        confidence_score=score,
                        similarity_score=score,
                    )
                )

            # Release the singleton creation lock
            self._release_singleton_lock(entity_type)

        logger.info(
            "Resolved entity %s/%s — %d candidate(s), primary: %s",
            entity_mention.identifier.source_id,
            entity_mention.identifier.request_id,
            len(candidates),
            candidates[0].cluster_id if candidates else "none",
        )

        return ResolutionResult(
            entity_mention_id=entity_mention.identifier,
            candidates=candidates,
        )

    def _compute_similarity_loop(
        self,
        clusters: list[Cluster],
        excluded: set[str],
        embedding: list[float] | None,
        content: str,
    ) -> list[tuple[Cluster, float]]:
        """Brute-force similarity loop — fallback when vector search is unavailable.

        Uses vectorized numpy matrix multiplication when embeddings are available,
        falling back to per-cluster text similarity otherwise.
        """
        # Separate clusters into those with embeddings and those without
        embed_clusters: list[Cluster] = []
        embed_vectors: list[list[float]] = []
        text_clusters: list[Cluster] = []

        for cluster in clusters:
            if cluster.cluster_id in excluded:
                continue
            if embedding and cluster.embedding:
                embed_clusters.append(cluster)
                embed_vectors.append(cluster.embedding)
            else:
                text_clusters.append(cluster)

        scored: list[tuple[Cluster, float]] = []

        # Vectorized cosine similarity for all clusters with embeddings
        if embed_clusters and embedding:
            query_vec = np.asarray(embedding, dtype=np.float64)
            query_norm = np.linalg.norm(query_vec)
            if query_norm > 0.0:
                matrix = np.array(embed_vectors, dtype=np.float64)
                # Compute all cosine similarities in one matrix operation
                norms = np.linalg.norm(matrix, axis=1)
                # Avoid division by zero
                valid_mask = norms > 0.0
                similarities = np.zeros(len(embed_clusters))
                if valid_mask.any():
                    dots = matrix[valid_mask] @ query_vec
                    similarities[valid_mask] = dots / (norms[valid_mask] * query_norm)

                for i, cluster in enumerate(embed_clusters):
                    sim = float(max(0.0, min(1.0, similarities[i])))
                    if sim >= self._config.confidence_threshold:
                        scored.append((cluster, sim))

        # Text-based fallback for clusters without embeddings
        for cluster in text_clusters:
            representative = cluster.representative_content or ""
            if not representative:
                continue
            similarity = self._similarity.compute(content, representative)
            if similarity >= self._config.confidence_threshold:
                scored.append((cluster, similarity))

        logger.info(
            "engine-resolve SIMILARITY method=brute_force clusters_checked=%d above_confidence=%d best=%.4f",
            len(embed_clusters) + len(text_clusters),
            len(scored),
            max((s for _, s in scored), default=0.0),
        )
        return scored

    def _acquire_singleton_lock(self, entity_type: str) -> bool:
        """Acquire a per-entity-type lock for singleton creation (blocking).

        Blocks until the lock is available. Returns True always.
        Workers serialize through this lock when creating new clusters
        to prevent duplicate singletons for identical entities.
        """
        with self._singleton_locks_guard:
            if entity_type not in self._singleton_locks:
                self._singleton_locks[entity_type] = threading.Lock()
            lock = self._singleton_locks[entity_type]

        lock.acquire()
        return True

    def _release_singleton_lock(self, entity_type: str) -> None:
        """Release the per-entity-type singleton creation lock."""
        with self._singleton_locks_guard:
            lock = self._singleton_locks.get(entity_type)
        if lock:
            try:
                lock.release()
                logger.debug("Singleton lock RELEASED for entity_type=%s", entity_type)
            except RuntimeError:
                pass  # Lock wasn't held (defensive)

    def _compute_canonical_id(self, identifier: EntityMentionIdentifier) -> str:
        """
        Compute a deterministic canonical ID from the entity mention triad.

        As per the ERS contract, the canonical ID is derived from
        sha256(source_id + request_id + entity_type).

        Args:
            identifier: The entity mention identifier triad.

        Returns:
            A hex string representing the canonical cluster ID.
        """
        composite = f"{identifier.source_id}{identifier.request_id}{identifier.entity_type}"
        return hashlib.sha256(composite.encode()).hexdigest()

    def _apply_identifier_adjustments(
        self,
        scored_clusters: list[tuple[Cluster, float]],
        entity_properties: dict[str, str] | None,
    ) -> list[tuple[Cluster, float]]:
        """Apply Q1 (exact-match boost) and Q6 (mismatch penalty) based on legal_identifier.
        
        Compares the incoming entity's legal_identifier against each cluster representative's
        stored parsed_representation to adjust similarity scores.
        """
        if not entity_properties:
            return scored_clusters
        
        incoming_id = entity_properties.get("legal_identifier", "").strip()
        if not incoming_id:
            return scored_clusters
        
        adjusted: list[tuple[Cluster, float]] = []
        for cluster, score in scored_clusters:
            # Get the representative's parsed_representation to compare identifiers
            rep_id = ""
            if cluster.representative_source_id and cluster.representative_request_id:
                rep_entity = self._storage.get_entity(
                    cluster.representative_source_id,
                    cluster.representative_request_id,
                    cluster.entity_type,
                )
                if rep_entity and rep_entity.parsed_representation:
                    try:
                        rep_props = json.loads(rep_entity.parsed_representation)
                        rep_id = rep_props.get("legal_identifier", "").strip()
                    except (json.JSONDecodeError, TypeError):
                        pass
            
            if rep_id and incoming_id:
                if incoming_id == rep_id:
                    # Q1: Exact match boost
                    score = min(1.0, score + self._config.identifier_exact_match_boost)
                    logger.debug("Q1 identifier boost: %s == %s, score=%.4f", incoming_id, rep_id, score)
                else:
                    # Q6: Mismatch penalty
                    score = max(0.0, score - self._config.identifier_mismatch_penalty)
                    logger.debug("Q6 identifier penalty: %s != %s, score=%.4f", incoming_id, rep_id, score)
            
            adjusted.append((cluster, score))
        
        return adjusted

    def _maybe_update_representative(
        self,
        cluster_id: str,
        new_entity: StoredEntity,
        similarity_score: float,
        new_properties: dict[str, str] | None,
    ) -> None:
        """Q7: Update representative if new entity is near-identical and more complete.
        
        Conditions for update:
        1. similarity_score >= representative_update_threshold (near-exact match)
        2. New entity has MORE non-empty extracted properties than current representative
        """
        if similarity_score < self._config.representative_update_threshold:
            return
        if not new_properties or not new_entity.embedding:
            return
        
        # Count properties in new entity
        new_prop_count = sum(1 for v in new_properties.values() if v)
        
        # Get current representative's property count
        cluster = self._storage.get_cluster(cluster_id)
        if not cluster or not cluster.representative_source_id:
            return
        
        rep_entity = self._storage.get_entity(
            cluster.representative_source_id,
            cluster.representative_request_id,
            cluster.entity_type,
        )
        if not rep_entity:
            return
        
        rep_prop_count = 0
        if rep_entity.parsed_representation:
            try:
                rep_props = json.loads(rep_entity.parsed_representation)
                rep_prop_count = sum(1 for v in rep_props.values() if v)
            except (json.JSONDecodeError, TypeError):
                pass
        
        if new_prop_count > rep_prop_count:
            logger.info(
                "Q7 representative update: cluster=%.20s new_rep=%s/%s (props: %d > %d)",
                cluster_id, new_entity.source_id, new_entity.request_id,
                new_prop_count, rep_prop_count,
            )
            self._storage.update_cluster_representative(
                cluster_id,
                source_id=new_entity.source_id,
                request_id=new_entity.request_id,
                content=new_entity.content,
                embedding=new_entity.embedding,
                blocking_keys=compute_blocking_keys(new_entity.parsed_representation),
            )
