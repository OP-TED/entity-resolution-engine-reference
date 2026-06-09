"""
Storage Module
==============

Provides persistence backends for clusters and entity mentions.
Implements a pluggable interface so different backends can be swapped
via configuration without changing application code.

Supported backends:
    - InMemoryStorage: Fast, no persistence (testing/development)
    - MongoDBStorage: MongoDB 8.x document store (see storage_mongodb.py)
    - PostgresStorage: PostgreSQL + pgvector (see storage_postgres.py)

The storage layer is responsible for:
    - Storing entity mentions and their cluster assignments
    - Retrieving cluster members for similarity comparison
    - Creating and updating clusters
    - Clearing all data for rebuild operations
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Optional

from ere.config import StorageConfig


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


@dataclass
class Cluster:
    """
    A cluster of equivalent entity mentions.

    Each cluster has a unique ID and contains references to all entity mentions
    that have been determined to refer to the same real-world entity.
    """

    cluster_id: str
    entity_type: str
    members: list[StoredEntity] = field(default_factory=list)
    # Representative content used for similarity comparisons against new mentions
    representative_content: Optional[str] = None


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
    def add_entity_to_cluster(self, cluster_id: str, entity: StoredEntity) -> None:
        """
        Add an entity mention to an existing cluster.

        Args:
            cluster_id: The target cluster.
            entity: The entity to add.
        """
        ...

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

    def _entity_key(self, source_id: str, request_id: str, entity_type: str) -> str:
        """Build a composite key from the entity triad."""
        return f"{source_id}::{request_id}::{entity_type}"

    def store_entity(self, entity: StoredEntity) -> None:
        key = self._entity_key(entity.source_id, entity.request_id, entity.entity_type)
        self._entities[key] = entity

    def get_entity(self, source_id: str, request_id: str, entity_type: str) -> Optional[StoredEntity]:
        key = self._entity_key(source_id, request_id, entity_type)
        return self._entities.get(key)

    def get_cluster(self, cluster_id: str) -> Optional[Cluster]:
        return self._clusters.get(cluster_id)

    def get_all_clusters(self, entity_type: Optional[str] = None) -> list[Cluster]:
        clusters = list(self._clusters.values())
        if entity_type:
            clusters = [c for c in clusters if c.entity_type == entity_type]
        return clusters

    def create_cluster(self, cluster: Cluster) -> None:
        self._clusters[cluster.cluster_id] = cluster

    def add_entity_to_cluster(self, cluster_id: str, entity: StoredEntity) -> None:
        cluster = self._clusters.get(cluster_id)
        if cluster is None:
            raise ValueError(f"Cluster not found: {cluster_id}")
        cluster.members.append(entity)
        entity.cluster_id = cluster_id
        # Update representative content to latest member (simple strategy)
        cluster.representative_content = entity.content

    def clear_all(self) -> None:
        self._entities.clear()
        self._clusters.clear()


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
