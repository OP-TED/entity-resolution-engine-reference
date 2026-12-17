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
from ere.similarity_utils import cosine_similarity
from ere.storage import Cluster, ClusterMember, StorageBackend, StoredEntity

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
        Create B-tree and vector search indexes on collections.

        B-tree indexes:
            - entity_triad_unique: unique compound on (source_id, request_id, entity_type)
            - cluster_id_unique: unique on cluster_id
            - cluster_entity_type: filter on entity_type

        Vector search indexes (MongoDB 8.0+ / Atlas):
            - entity_embedding_vector_search on entities.embedding
            - cluster_embedding_vector_search on clusters.embedding

        Vector search indexes are created with a graceful fallback — if the deployment
        does not support Atlas Vector Search (community MongoDB without mongot), a
        warning is logged and the service continues using in-memory cosine similarity.
        """
        # ── B-tree indexes ────────────────────────────────────────────────────
        self._entities.create_index(
            [("source_id", 1), ("request_id", 1), ("entity_type", 1)],
            unique=True,
            name="entity_triad_unique",
        )
        self._clusters.create_index(
            [("cluster_id", 1)],
            unique=True,
            name="cluster_id_unique",
        )
        self._clusters.create_index(
            [("entity_type", 1)],
            name="cluster_entity_type",
        )
        self._clusters.create_index(
            [("blocking_keys", 1)],
            name="cluster_blocking_keys",
        )

        # ── Atlas Vector Search indexes (MongoDB 8.0+) ────────────────────────
        # These enable $vectorSearch queries with HNSW-backed ANN search.
        # The index definition includes a "filter" field on entity_type so that
        # $vectorSearch can pre-filter by entity type without a post-filter scan.
        self._create_vector_index(
            self._entities,
            name="entity_embedding_vector_search",
        )
        self._create_vector_index(
            self._clusters,
            name="cluster_embedding_vector_search",
        )

    def _create_vector_index(self, collection, *, name: str) -> None:
        """
        Create an Atlas Vector Search index on a collection's embedding field.

        Silently skips if the deployment does not support Atlas Vector Search
        (standard community MongoDB without the Atlas Search engine running).
        """
        try:
            from pymongo.operations import SearchIndexModel

            model = SearchIndexModel(
                definition={
                    "fields": [
                        {
                            "type": "vector",
                            "path": "embedding",
                            "numDimensions": self._config.vector_dimension,
                            "similarity": "cosine",
                        },
                        {
                            "type": "filter",
                            "path": "entity_type",
                        },
                    ]
                },
                name=name,
                type="vectorSearch",
            )
            collection.create_search_index(model)
            logger.info("Atlas Vector Search index '%s' created on %s", name, collection.name)
        except Exception as exc:
            # Index already exists → ignore; unsupported deployment → warn and continue
            msg = str(exc).lower()
            if "already exists" in msg or getattr(exc, "code", None) in (85, 68):
                logger.debug("Vector search index '%s' already exists, skipping", name)
            else:
                logger.warning(
                    "Vector search index '%s' not created — $vectorSearch will fall back "
                    "to in-memory cosine similarity. Requires MongoDB Atlas or a self-managed "
                    "deployment with Atlas Search (mongot). Error: %s",
                    name,
                    exc,
                )

    def store_entity(self, entity: StoredEntity) -> None:
        """
        Persist an entity mention as a MongoDB document, including embedding when present.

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
            "embedding": entity.embedding,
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

        Uses a projection to exclude the members array and representative_content
        for performance — these fields can be large and aren't needed for the
        similarity comparison loop. The engine only needs cluster_id, entity_type,
        embedding, and representative identifiers.

        Full cluster details (with members) are fetched individually via
        get_cluster() when needed for assignment operations.
        """
        query = {}
        if entity_type:
            query["entity_type"] = entity_type

        # Lightweight projection: exclude large fields not needed for similarity
        projection = {
            "cluster_id": 1,
            "entity_type": 1,
            "embedding": 1,
            "representative_content": 1,
            "representative_source_id": 1,
            "representative_request_id": 1,
            "blocking_keys": 1,
            "_id": 0,
        }

        clusters = []
        for doc in self._clusters.find(query, projection):
            clusters.append(Cluster(
                cluster_id=doc["cluster_id"],
                entity_type=doc["entity_type"],
                embedding=doc.get("embedding"),
                representative_content=doc.get("representative_content"),
                representative_source_id=doc.get("representative_source_id"),
                representative_request_id=doc.get("representative_request_id"),
                members=[],  # Not loaded — use get_cluster() for full details
                blocking_keys=doc.get("blocking_keys", []),
            ))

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
            "representative_source_id": cluster.representative_source_id,
            "representative_request_id": cluster.representative_request_id,
            "members": [self._member_to_doc(m) for m in cluster.members],
            "embedding": cluster.embedding,
            "blocking_keys": cluster.blocking_keys,
        }

        self._clusters.insert_one(doc)

    def add_entity_to_cluster(self, cluster_id: str, entity: StoredEntity,
                             similarity_score: float = 1.0, confidence_score: float = 1.0) -> None:
        """
        Add an entity mention to an existing cluster.

        Uses $push to append a ClusterMember reference to the members array.
        """
        # Store entity first (idempotent upsert) — even if $push fails,
        # the entity has the correct cluster_id for consistency.
        entity.cluster_id = cluster_id
        self.store_entity(entity)

        member = ClusterMember(
            source_id=entity.source_id,
            request_id=entity.request_id,
            entity_type=entity.entity_type,
            similarity_score=similarity_score,
            confidence_score=confidence_score,
        )
        result = self._clusters.update_one(
            {"cluster_id": cluster_id},
            {
                "$push": {"members": self._member_to_doc(member)},
            },
        )

        if result.matched_count == 0:
            logger.warning("add_entity_to_cluster: cluster %s not found, entity stored but not linked", cluster_id)

    def remove_entity_from_cluster(
        self, cluster_id: str, source_id: str, request_id: str, entity_type: str
    ) -> None:
        """
        Remove an entity mention from a cluster's member list.

        Uses $pull to remove the matching member from the members array.
        No-op if the cluster doesn't exist or the entity isn't a member.
        """
        result = self._clusters.update_one(
            {"cluster_id": cluster_id},
            {
                "$pull": {
                    "members": {
                        "source_id": source_id,
                        "request_id": request_id,
                        "entity_type": entity_type,
                    }
                }
            },
        )
        if result.modified_count > 0:
            logger.info(
                "storage-remove_entity_from_cluster cluster=%.20s entity=%s/%s",
                cluster_id, source_id, request_id,
            )

    def store_cluster_embedding(self, cluster_id: str, embedding: list[float]) -> None:
        """Store or update the vector embedding for a cluster document."""
        result = self._clusters.update_one(
            {"cluster_id": cluster_id},
            {"$set": {"embedding": embedding}},
        )
        if result.matched_count == 0:
            raise ValueError(f"Cluster not found: {cluster_id}")

    def find_similar_clusters(
        self,
        embedding: list[float],
        entity_type: str,
        limit: int = 5,
        exclude_ids: Optional[list[str]] = None,
    ) -> list[tuple[str, float]]:
        """
        Find clusters most similar to the given embedding vector.

        Attempts Atlas Vector Search ($vectorSearch) first — available on MongoDB
        Atlas and self-managed 8.0+ deployments with Atlas Search (mongot).
        Falls back to an in-memory cosine scan if $vectorSearch is unavailable,
        which is correct but slower for large collections.

        Args:
            embedding: Query vector (must match configured vector_dimension).
            entity_type: Filter clusters by entity type.
            limit: Maximum number of results.
            exclude_ids: Cluster IDs to exclude from results.

        Returns:
            List of (cluster_id, similarity_score) tuples, ordered best-first.
        """
        exclude_ids = exclude_ids or []

        try:
            pipeline = [
                {
                    "$vectorSearch": {
                        "index": "cluster_embedding_vector_search",
                        "path": "embedding",
                        "queryVector": embedding,
                        # numCandidates must be >= limit; 20× gives good recall on small datasets
                        "numCandidates": max(limit * 20, 100),
                        # Over-fetch to absorb the excluded IDs we filter out below
                        "limit": limit + len(exclude_ids),
                        "filter": {"entity_type": entity_type},
                    }
                },
                {
                    "$project": {
                        "cluster_id": 1,
                        "score": {"$meta": "vectorSearchScore"},
                        "_id": 0,
                    }
                },
            ]
            results = list(self._clusters.aggregate(pipeline))
            return [
                (r["cluster_id"], float(r["score"]))
                for r in results
                if r["cluster_id"] not in exclude_ids
            ][:limit]

        except Exception as exc:
            logger.debug(
                "$vectorSearch unavailable, falling back to in-memory cosine similarity: %s", exc
            )
            return self._find_similar_clusters_fallback(embedding, entity_type, limit, exclude_ids)

    def _find_similar_clusters_fallback(
        self,
        embedding: list[float],
        entity_type: str,
        limit: int,
        exclude_ids: list[str],
    ) -> list[tuple[str, float]]:
        """In-memory cosine similarity scan — used when $vectorSearch is unavailable."""
        cursor = self._clusters.find(
            {"entity_type": entity_type, "embedding": {"$exists": True, "$ne": None}},
            {"cluster_id": 1, "embedding": 1, "_id": 0},
        )
        scored: list[tuple[str, float]] = []
        for doc in cursor:
            if doc["cluster_id"] in exclude_ids:
                continue
            cluster_vec = doc.get("embedding")
            if not cluster_vec:
                continue
            scored.append((doc["cluster_id"], cosine_similarity(embedding, cluster_vec)))
        scored.sort(key=lambda x: x[1], reverse=True)
        return scored[:limit]

    def clear_all(self) -> None:
        """
        Remove all stored data (used for rebuild operations).

        Drops all documents from both collections but preserves indexes.
        """
        self._entities.delete_many({})
        self._clusters.delete_many({})
        logger.info("MongoDB storage cleared (all entities and clusters removed)")

    def find_clusters_by_blocking_keys(
        self, keys: list[str], entity_type: str
    ) -> list[Cluster]:
        """Find clusters that share at least one blocking key.

        Uses a MongoDB $in query on the blocking_keys array field combined
        with an entity_type filter for efficient retrieval.

        Args:
            keys: Blocking keys computed from the incoming entity.
            entity_type: Filter clusters by entity type.

        Returns:
            List of clusters sharing at least one blocking key.
        """
        query = {
            "entity_type": entity_type,
            "blocking_keys": {"$in": keys},
        }
        projection = {
            "cluster_id": 1,
            "entity_type": 1,
            "embedding": 1,
            "representative_content": 1,
            "representative_source_id": 1,
            "representative_request_id": 1,
            "blocking_keys": 1,
            "_id": 0,
        }

        clusters = []
        for doc in self._clusters.find(query, projection):
            clusters.append(Cluster(
                cluster_id=doc["cluster_id"],
                entity_type=doc["entity_type"],
                embedding=doc.get("embedding"),
                representative_content=doc.get("representative_content"),
                representative_source_id=doc.get("representative_source_id"),
                representative_request_id=doc.get("representative_request_id"),
                members=[],
                blocking_keys=doc.get("blocking_keys", []),
            ))

        logger.info(
            "storage-find_clusters_by_blocking_keys keys=%s type=%s found=%d",
            keys, entity_type, len(clusters),
        )
        return clusters

    def update_cluster_representative(
        self, cluster_id: str, source_id: str, request_id: str,
        content: str, embedding: list[float] | None = None,
        blocking_keys: list[str] | None = None,
    ) -> None:
        """Update representative and re-score all members against new embedding."""
        from ere.similarity_utils import cosine_similarity
        
        update_doc = {
            "representative_source_id": source_id,
            "representative_request_id": request_id,
            "representative_content": content,
            "embedding": embedding,
        }
        if blocking_keys is not None:
            update_doc["blocking_keys"] = blocking_keys
        self._clusters.update_one(
            {"cluster_id": cluster_id},
            {"$set": update_doc},
        )
        
        # Re-score members if embedding is available
        if embedding:
            cluster_doc = self._clusters.find_one(
                {"cluster_id": cluster_id},
                {"members": 1}
            )
            if cluster_doc and cluster_doc.get("members"):
                updated_members = []
                for member_doc in cluster_doc["members"]:
                    entity = self.get_entity(
                        member_doc["source_id"],
                        member_doc["request_id"],
                        member_doc["entity_type"],
                    )
                    if entity and entity.embedding:
                        new_score = cosine_similarity(entity.embedding, embedding)
                        member_doc["similarity_score"] = new_score
                        member_doc["confidence_score"] = new_score
                    updated_members.append(member_doc)
                
                self._clusters.update_one(
                    {"cluster_id": cluster_id},
                    {"$set": {"members": updated_members}},
                )
        
        logger.info("storage-update_cluster_representative cluster=%.20s rep=%s/%s", cluster_id, source_id, request_id)

    # ─── Private Helpers ─────────────────────────────────────────────────────

    @staticmethod
    def _member_to_doc(member: "ClusterMember") -> dict:
        """Convert a ClusterMember to a MongoDB-compatible document."""
        return {
            "source_id": member.source_id,
            "request_id": member.request_id,
            "entity_type": member.entity_type,
            "similarity_score": member.similarity_score,
            "confidence_score": member.confidence_score,
        }

    @staticmethod
    def _doc_to_member(doc: dict) -> "ClusterMember":
        """Convert a MongoDB document to a ClusterMember."""
        return ClusterMember(
            source_id=doc["source_id"],
            request_id=doc["request_id"],
            entity_type=doc["entity_type"],
            similarity_score=doc.get("similarity_score", 1.0),
            confidence_score=doc.get("confidence_score", 1.0),
        )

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
            embedding=doc.get("embedding"),
        )

    def _doc_to_cluster(self, doc: dict) -> Cluster:
        """Convert a MongoDB document to a Cluster with its members."""
        members = [self._doc_to_member(m) for m in doc.get("members", [])]
        return Cluster(
            cluster_id=doc["cluster_id"],
            entity_type=doc["entity_type"],
            members=members,
            representative_content=doc.get("representative_content"),
            representative_source_id=doc.get("representative_source_id"),
            representative_request_id=doc.get("representative_request_id"),
            embedding=doc.get("embedding"),
            blocking_keys=doc.get("blocking_keys", []),
        )
