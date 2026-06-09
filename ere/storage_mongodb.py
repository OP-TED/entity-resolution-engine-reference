"""
MongoDB Storage Backend
=======================

Persistent storage implementation using MongoDB 8.x as the document store.

This backend stores entity mentions and clusters as MongoDB documents,
providing durable persistence across service restarts. It uses:
    - One collection for entity mentions (indexed by the identification triad)
    - One collection for clusters (indexed by cluster_id and entity_type)

Licensing Note:
    MongoDB 8.x is licensed under the Server Side Public License (SSPL),
    which is NOT an OSI-approved open-source license. The SSPL imposes
    restrictions on offering MongoDB as a service. If SSPL compliance is
    a concern for your deployment, consider FerretDB (Apache 2.0 licensed)
    as a wire-protocol-compatible alternative. FerretDB support is on the
    project roadmap.

Requirements:
    - pymongo >= 4.7 (pip install pymongo)
    - MongoDB 8.x server (or FerretDB as a drop-in replacement)

Usage:
    from ere.config import StorageMongoConfig
    from ere.storage_mongodb import MongoDBStorage

    config = StorageMongoConfig(uri="mongodb://localhost:27017", database="ere")
    storage = MongoDBStorage(config)
"""

import logging
from typing import Optional

from ere.config import StorageMongoConfig
from ere.storage import Cluster, StorageBackend, StoredEntity

logger = logging.getLogger(__name__)


class MongoDBStorage(StorageBackend):
    """
    MongoDB-backed persistent storage for clusters and entity mentions.

    Documents are stored in two collections:
        - entities: One document per entity mention, keyed by (source_id, request_id, entity_type)
        - clusters: One document per cluster, with embedded member references

    Indexes are created on first use to ensure query performance.
    """

    def __init__(self, config: StorageMongoConfig) -> None:
        """
        Initialize the MongoDB storage backend.

        Connects to MongoDB and ensures indexes exist on the target collections.

        Args:
            config: MongoDB connection and collection configuration.

        Raises:
            ImportError: If pymongo is not installed.
            pymongo.errors.ConnectionFailure: If MongoDB is unreachable.
        """
        try:
            from pymongo import MongoClient
        except ImportError as e:
            raise ImportError(
                "pymongo is required for the MongoDB storage backend. "
                "Install it with: pip install pymongo"
            ) from e

        self._config = config
        self._client = MongoClient(config.uri)
        self._db = self._client[config.database]
        self._entities = self._db[config.entities_collection]
        self._clusters = self._db[config.clusters_collection]

        # Ensure indexes for efficient queries
        self._ensure_indexes()

        logger.info(
            "MongoDB storage initialized: %s/%s",
            config.uri,
            config.database,
        )

    def _ensure_indexes(self) -> None:
        """
        Create indexes on collections for efficient lookups.

        Entity index: unique compound index on the identification triad.
        Cluster indexes: unique on cluster_id, secondary on entity_type.
        """
        # Unique index on entity triad — prevents duplicate entities
        self._entities.create_index(
            [("source_id", 1), ("request_id", 1), ("entity_type", 1)],
            unique=True,
            name="entity_triad_unique",
        )

        # Unique index on cluster_id
        self._clusters.create_index(
            [("cluster_id", 1)],
            unique=True,
            name="cluster_id_unique",
        )

        # Secondary index on entity_type for filtered queries
        self._clusters.create_index(
            [("entity_type", 1)],
            name="cluster_entity_type",
        )

    def store_entity(self, entity: StoredEntity) -> None:
        """
        Persist an entity mention as a MongoDB document.

        Uses upsert to handle idempotent re-submissions gracefully.
        """
        doc = {
            "source_id": entity.source_id,
            "request_id": entity.request_id,
            "entity_type": entity.entity_type,
            "content": entity.content,
            "content_type": entity.content_type,
            "cluster_id": entity.cluster_id,
            "parsed_representation": entity.parsed_representation,
        }

        # Upsert: insert or update if the triad already exists
        self._entities.update_one(
            {
                "source_id": entity.source_id,
                "request_id": entity.request_id,
                "entity_type": entity.entity_type,
            },
            {"$set": doc},
            upsert=True,
        )

    def get_entity(
        self, source_id: str, request_id: str, entity_type: str
    ) -> Optional[StoredEntity]:
        """Retrieve an entity by its identification triad."""
        doc = self._entities.find_one(
            {
                "source_id": source_id,
                "request_id": request_id,
                "entity_type": entity_type,
            }
        )
        if doc is None:
            return None

        return self._doc_to_entity(doc)

    def get_cluster(self, cluster_id: str) -> Optional[Cluster]:
        """Retrieve a cluster by its ID, including all member entities."""
        doc = self._clusters.find_one({"cluster_id": cluster_id})
        if doc is None:
            return None

        return self._doc_to_cluster(doc)

    def get_all_clusters(self, entity_type: Optional[str] = None) -> list[Cluster]:
        """
        Retrieve all clusters, optionally filtered by entity type.

        For large datasets, consider pagination or streaming.
        """
        query = {}
        if entity_type:
            query["entity_type"] = entity_type

        clusters = []
        for doc in self._clusters.find(query):
            clusters.append(self._doc_to_cluster(doc))

        return clusters

    def create_cluster(self, cluster: Cluster) -> None:
        """
        Create a new cluster document in MongoDB.

        Members are stored as embedded documents within the cluster.
        """
        doc = {
            "cluster_id": cluster.cluster_id,
            "entity_type": cluster.entity_type,
            "representative_content": cluster.representative_content,
            "members": [self._entity_to_doc(m) for m in cluster.members],
        }

        self._clusters.insert_one(doc)

    def add_entity_to_cluster(self, cluster_id: str, entity: StoredEntity) -> None:
        """
        Add an entity mention to an existing cluster.

        Uses $push to append to the members array and updates the
        representative content atomically.
        """
        result = self._clusters.update_one(
            {"cluster_id": cluster_id},
            {
                "$push": {"members": self._entity_to_doc(entity)},
                "$set": {"representative_content": entity.content},
            },
        )

        if result.matched_count == 0:
            raise ValueError(f"Cluster not found: {cluster_id}")

        # Also update the entity's cluster_id in the entities collection
        entity.cluster_id = cluster_id
        self.store_entity(entity)

    def clear_all(self) -> None:
        """
        Remove all stored data (used for rebuild operations).

        Drops all documents from both collections but preserves indexes.
        """
        self._entities.delete_many({})
        self._clusters.delete_many({})
        logger.info("MongoDB storage cleared (all entities and clusters removed)")

    # ─── Private Helpers ─────────────────────────────────────────────────────

    @staticmethod
    def _entity_to_doc(entity: StoredEntity) -> dict:
        """Convert a StoredEntity to a MongoDB-compatible document."""
        return {
            "source_id": entity.source_id,
            "request_id": entity.request_id,
            "entity_type": entity.entity_type,
            "content": entity.content,
            "content_type": entity.content_type,
            "cluster_id": entity.cluster_id,
            "parsed_representation": entity.parsed_representation,
        }

    @staticmethod
    def _doc_to_entity(doc: dict) -> StoredEntity:
        """Convert a MongoDB document to a StoredEntity."""
        return StoredEntity(
            source_id=doc["source_id"],
            request_id=doc["request_id"],
            entity_type=doc["entity_type"],
            content=doc["content"],
            content_type=doc["content_type"],
            cluster_id=doc.get("cluster_id"),
            parsed_representation=doc.get("parsed_representation"),
        )

    def _doc_to_cluster(self, doc: dict) -> Cluster:
        """Convert a MongoDB document to a Cluster with its members."""
        members = [self._doc_to_entity(m) for m in doc.get("members", [])]
        return Cluster(
            cluster_id=doc["cluster_id"],
            entity_type=doc["entity_type"],
            members=members,
            representative_content=doc.get("representative_content"),
        )
