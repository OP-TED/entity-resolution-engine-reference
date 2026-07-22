"""
Storage Module
==============

Provides persistence backends for clusters and entity mentions.
Implements a pluggable interface so different backends can be swapped
via configuration without changing application code.

Features:
    - Abstract ``StorageBackend`` interface (Strategy pattern)
    - InMemoryStorage for zero-dependency testing and development
    - Factory function for backend instantiation from config
    - Thread-safe data structures (when using InMemoryStorage in single-threaded mode)

Supported Backends:
    - InMemoryStorage: Fast, no persistence (testing/development)
    - MongoDBStorage: MongoDB 8.x document store (see storage_mongodb.py)
    - PostgresStorage: PostgreSQL + pgvector (see storage_postgres.py)

Usage:
    from ere.storage import create_storage, InMemoryStorage
    from ere.config import StorageConfig

    # Direct instantiation for testing
    storage = InMemoryStorage()
    storage.store_entity(entity)

    # Factory from config (production)
    config = StorageConfig(backend="mongodb")
    storage = create_storage(config)

Dependencies:
    - pydantic (via ere.config): Configuration validation.
    - pymongo (optional): Required only for MongoDB backend.
    - psycopg (optional): Required only for PostgreSQL backend.

Architecture:
    The module follows the **Strategy Pattern** (GoF): the StorageBackend ABC
    defines the contract, and concrete implementations are selected at runtime
    via the ``create_storage`` factory. This allows the service layer and engine
    to work with any backend without conditional logic.

The storage layer is responsible for:
    - Storing entity mentions and their cluster assignments
    - Retrieving cluster members for similarity comparison
    - Creating and updating clusters
    - Clearing all data for rebuild operations
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
import logging
import threading
from typing import Optional

from ere.config import StorageConfig

logger = logging.getLogger(__name__)


# ─── Data Structures ─────────────────────────────────────────────────────────


@dataclass
class StoredEntity:
    """An entity mention stored in the ERE's internal state."""

    source_id: str
    request_id: str
    entity_type: str
    content: str
    content_type: str
    cluster_id: Optional[str] = None
    parsed_representation: Optional[str] = None
    embedding: Optional[list[float]] = None


@dataclass
class ClusterMember:
    """A reference to an entity mention within a cluster, with scores.

    Stores the identity triad plus the similarity and confidence scores
    computed against the cluster's representative entity at join time.
    """

    source_id: str
    request_id: str
    entity_type: str
    similarity_score: float = 1.0
    confidence_score: float = 1.0


@dataclass
class Cluster:
    """
    A cluster of equivalent entity mentions.

    Each cluster has a unique ID and contains references to all entity mentions
    that have been determined to refer to the same real-world entity.

    The representative_content holds the TTL of the most representative entity
    (the first entity that created the cluster). The representative entity's
    embedding (stored in the entities collection) is used for similarity
    comparison against new incoming entities.
    """

    cluster_id: str
    entity_type: str
    members: list[ClusterMember] = field(default_factory=list)
    # TTL content of the most representative entity (the cluster founder)
    representative_content: Optional[str] = None
    # Source/request ID of the representative entity (for embedding lookup)
    representative_source_id: Optional[str] = None
    representative_request_id: Optional[str] = None
    # Representative embedding vector (stored on cluster for fast $vectorSearch)
    embedding: Optional[list[float]] = None
    # Blocking keys for Q4 pre-filter (computed from representative properties)
    blocking_keys: list[str] = field(default_factory=list)


# ─── Storage Interface ───────────────────────────────────────────────────────


class StorageBackend(ABC):
    """
    Abstract interface for cluster/entity persistence.

    Implementations must be thread-safe if the ERE processes requests concurrently.
    """

    @abstractmethod
    def store_entity(self, entity: StoredEntity) -> None:
        """
        Persist an entity mention.

        Args:
            entity: The entity to store.
        """
        ...

    @abstractmethod
    def get_entity(self, source_id: str, request_id: str, entity_type: str) -> Optional[StoredEntity]:
        """
        Retrieve a stored entity by its identification triad.

        Args:
            source_id: The originating source ID.
            request_id: The request ID.
            entity_type: The entity type URI.

        Returns:
            The stored entity, or None if not found.
        """
        ...

    @abstractmethod
    def get_cluster(self, cluster_id: str) -> Optional[Cluster]:
        """
        Retrieve a cluster by its ID.

        Args:
            cluster_id: The cluster identifier.

        Returns:
            The cluster with its members, or None if not found.
        """
        ...

    @abstractmethod
    def get_all_clusters(self, entity_type: Optional[str] = None) -> list[Cluster]:
        """
        Retrieve all clusters, optionally filtered by entity type.

        Args:
            entity_type: If provided, only return clusters of this type.

        Returns:
            List of clusters.
        """
        ...

    @abstractmethod
    def create_cluster(self, cluster: Cluster) -> None:
        """
        Create a new cluster.

        Args:
            cluster: The cluster to persist.
        """
        ...

    @abstractmethod
    def add_entity_to_cluster(self, cluster_id: str, entity: StoredEntity,
                             similarity_score: float = 1.0, confidence_score: float = 1.0) -> None:
        """
        Add an entity mention to an existing cluster with its scores.

        Args:
            cluster_id: The target cluster.
            entity: The entity to add.
            similarity_score: Similarity against the cluster representative.
            confidence_score: Confidence score for this assignment.
        """
        ...

    @abstractmethod
    def remove_entity_from_cluster(
        self, cluster_id: str, source_id: str, request_id: str, entity_type: str
    ) -> None:
        """
        Remove an entity mention from a cluster's member list.

        Used during re-resolution when a curator rejects a placement and the
        entity needs to move to a different cluster. If the entity is not a
        member of the cluster, this is a no-op.

        Args:
            cluster_id: The cluster to remove the entity from.
            source_id: Entity's source ID.
            request_id: Entity's request ID.
            entity_type: Entity's type.
        """
        ...

    @abstractmethod
    def store_cluster_embedding(self, cluster_id: str, embedding: list[float]) -> None:
        """
        Store or update the vector embedding for a cluster.

        Args:
            cluster_id: The cluster to update.
            embedding: Embedding vector for the cluster's representative content.

        Raises:
            ValueError: If the cluster does not exist.
        """
        ...

    def find_similar_clusters(
        self,
        embedding: list[float],
        entity_type: str,
        limit: int = 10,
        exclude_ids: list[str] | None = None,
    ) -> list[tuple[str, float]]:
        """
        Find clusters most similar to the given embedding vector.

        Returns clusters ranked by similarity score (best-first). Implementations
        may use vector search indexes (e.g., $vectorSearch, pgvector HNSW) for
        efficient ANN queries, or fall back to brute-force cosine scan.

        This method has a default implementation that returns an empty list,
        signaling to the engine that it should use the legacy Python-side loop.
        Storage backends that support vector search override this method.

        Args:
            embedding: Query vector.
            entity_type: Filter clusters by entity type.
            limit: Maximum number of results.
            exclude_ids: Cluster IDs to exclude from results.

        Returns:
            List of (cluster_id, similarity_score) tuples, ordered best-first.
            Empty list if vector search is not supported by this backend.
        """
        return []

    @abstractmethod
    def update_cluster_representative(
        self, cluster_id: str, source_id: str, request_id: str,
        content: str, embedding: list[float] | None = None,
        blocking_keys: list[str] | None = None,
    ) -> None:
        """Update the cluster's representative entity and embedding.
        
        Also re-scores all existing members against the new representative embedding.
        
        Args:
            cluster_id: The cluster to update.
            source_id: New representative's source_id.
            request_id: New representative's request_id.
            content: New representative's TTL content.
            embedding: New representative's embedding vector.
            blocking_keys: Updated blocking keys for the new representative (Q4).
        """
        ...

    def find_clusters_by_blocking_keys(
        self, keys: list[str], entity_type: str
    ) -> list[Cluster]:
        """Find clusters that share at least one blocking key with the given keys.

        Default implementation falls back to get_all_clusters (for backends that
        don't support blocking key queries natively).

        Args:
            keys: Blocking keys computed from the incoming entity.
            entity_type: Filter clusters by entity type.

        Returns:
            List of clusters sharing at least one blocking key.
        """
        return self.get_all_clusters(entity_type=entity_type)

    @abstractmethod
    def clear_all(self) -> None:
        """Remove all stored data (used for rebuild operations)."""
        ...


# ─── In-Memory Implementation ────────────────────────────────────────────────


class InMemoryStorage(StorageBackend):
    """
    Simple in-memory storage backend.

    Suitable for testing and development. All data is lost on restart.
    """

    def __init__(self) -> None:
        self._entities: dict[str, StoredEntity] = {}
        self._clusters: dict[str, Cluster] = {}
        self._lock = threading.Lock()

    def _entity_key(self, source_id: str, request_id: str, entity_type: str) -> str:
        """Build a composite key from the entity triad."""
        return f"{source_id}::{request_id}::{entity_type}"

    def store_entity(self, entity: StoredEntity) -> None:
        key = self._entity_key(entity.source_id, entity.request_id, entity.entity_type)
        with self._lock:
            self._entities[key] = entity
        logger.info("storage-store_entity key=%s", key)

    def get_entity(self, source_id: str, request_id: str, entity_type: str) -> Optional[StoredEntity]:
        key = self._entity_key(source_id, request_id, entity_type)
        entity = self._entities.get(key)
        logger.info("storage-get_entity key=%s found=%s", key, entity is not None)
        return entity

    def get_cluster(self, cluster_id: str) -> Optional[Cluster]:
        cluster = self._clusters.get(cluster_id)
        logger.info("storage-get_cluster id=%.20s found=%s", cluster_id, cluster is not None)
        return cluster

    def get_all_clusters(self, entity_type: Optional[str] = None) -> list[Cluster]:
        with self._lock:
            clusters = list(self._clusters.values())
        if entity_type:
            clusters = [c for c in clusters if c.entity_type == entity_type]
        logger.info("storage-get_all_clusters entity_type=%s count=%d", entity_type, len(clusters))
        return clusters

    def create_cluster(self, cluster: Cluster) -> None:
        with self._lock:
            self._clusters[cluster.cluster_id] = cluster
        logger.info("storage-create_cluster id=%.20s type=%s", cluster.cluster_id, cluster.entity_type)

    def add_entity_to_cluster(self, cluster_id: str, entity: StoredEntity,
                             similarity_score: float = 1.0, confidence_score: float = 1.0) -> None:
        with self._lock:
            cluster = self._clusters.get(cluster_id)
            if cluster is None:
                raise ValueError(f"Cluster not found: {cluster_id}")
            member = ClusterMember(
                source_id=entity.source_id,
                request_id=entity.request_id,
                entity_type=entity.entity_type,
                similarity_score=similarity_score,
                confidence_score=confidence_score,
            )
            cluster.members.append(member)
            entity.cluster_id = cluster_id
        logger.info("storage-add_entity_to_cluster cluster=%.20s members=%d sim=%.4f", cluster_id, len(cluster.members), similarity_score)

    def remove_entity_from_cluster(
        self, cluster_id: str, source_id: str, request_id: str, entity_type: str
    ) -> None:
        with self._lock:
            cluster = self._clusters.get(cluster_id)
            if cluster is None:
                return
            original_count = len(cluster.members)
            cluster.members = [
                m for m in cluster.members
                if not (m.source_id == source_id and m.request_id == request_id and m.entity_type == entity_type)
            ]
            removed = original_count - len(cluster.members)
        if removed:
            logger.info(
                "storage-remove_entity_from_cluster cluster=%.20s entity=%s/%s removed=%d remaining=%d",
                cluster_id, source_id, request_id, removed, len(cluster.members),
            )

    def store_cluster_embedding(self, cluster_id: str, embedding: list[float]) -> None:
        cluster = self._clusters.get(cluster_id)
        if cluster is None:
            raise ValueError(f"Cluster not found: {cluster_id}")
        cluster.embedding = embedding
        logger.info("storage-store_cluster_embedding cluster=%.20s dim=%d", cluster_id, len(embedding))

    def clear_all(self) -> None:
        self._entities.clear()
        self._clusters.clear()
        logger.info("storage-clear_all")

    def update_cluster_representative(
        self, cluster_id: str, source_id: str, request_id: str,
        content: str, embedding: list[float] | None = None,
        blocking_keys: list[str] | None = None,
    ) -> None:
        from ere.similarity_utils import cosine_similarity
        with self._lock:
            cluster = self._clusters.get(cluster_id)
            if cluster is None:
                return
            cluster.representative_source_id = source_id
            cluster.representative_request_id = request_id
            cluster.representative_content = content
            cluster.embedding = embedding
            if blocking_keys is not None:
                cluster.blocking_keys = blocking_keys
            # Re-score existing members against new representative
            if embedding:
                for member in cluster.members:
                    entity = self._entities.get(
                        self._entity_key(member.source_id, member.request_id, member.entity_type)
                    )
                    if entity and entity.embedding:
                        member.similarity_score = cosine_similarity(entity.embedding, embedding)
                        member.confidence_score = member.similarity_score
        logger.info("storage-update_cluster_representative cluster=%.20s rep=%s/%s", cluster_id, source_id, request_id)

    def find_clusters_by_blocking_keys(
        self, keys: list[str], entity_type: str
    ) -> list[Cluster]:
        """Find clusters sharing at least one blocking key (in-memory scan)."""
        key_set = set(keys)
        with self._lock:
            return [
                c for c in self._clusters.values()
                if c.entity_type == entity_type and key_set.intersection(c.blocking_keys)
            ]


# ─── Factory ─────────────────────────────────────────────────────────────────


def create_storage(config: StorageConfig) -> StorageBackend:
    """
    Factory function to create the appropriate storage backend from configuration.

    Supported backends:
        - "in_memory": InMemoryStorage (no external dependencies)
        - "mongodb": MongoDBStorage (requires pymongo + MongoDB/FerretDB)
        - "postgres": PostgresStorage (requires psycopg + PostgreSQL with pgvector)

    Args:
        config: Storage configuration section.

    Returns:
        An initialized StorageBackend instance.

    Raises:
        ValueError: If the configured backend is not supported.
        ImportError: If required driver package is not installed.
    """
    match config.backend:
        case "in_memory":
            return InMemoryStorage()
        case "mongodb":
            from ere.storage_mongodb import MongoDBStorage

            return MongoDBStorage(config.mongodb)
        case "postgres":
            from ere.storage_postgres import PostgresStorage

            return PostgresStorage(config.postgres)
        case _:
            raise ValueError(
                f"Unsupported storage backend: '{config.backend}'. "
                f"Supported: in_memory, mongodb, postgres"
            )
