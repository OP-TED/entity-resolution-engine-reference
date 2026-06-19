"""
PostgreSQL + pgvector Storage Backend
=====================================

Persistent storage implementation using PostgreSQL with the pgvector extension
for efficient vector similarity search.

This backend stores entity mentions and clusters in relational tables and
leverages pgvector for embedding-based similarity queries. It uses:
    - `entities` table: Stores entity mentions with their identification triad
    - `clusters` table: Stores cluster metadata and representative content
    - `cluster_members` table: Junction table linking entities to clusters
    - pgvector column on clusters for optional embedding-based similarity

The pgvector extension enables the engine to perform approximate nearest
neighbour (ANN) searches directly in the database, which is useful for
production ERE implementations that use embedding models.

Requirements:
    - psycopg[binary] >= 3.1 (pip install "psycopg[binary]")
    - PostgreSQL 15+ with pgvector extension installed
    - CREATE EXTENSION vector; (run once on the database)

Usage:
    from ere.config import StoragePostgresConfig
    from ere.storage_postgres import PostgresStorage

    config = StoragePostgresConfig(host="localhost", database="ere", user="ere")
    storage = PostgresStorage(config)
"""

import logging
from typing import Optional

from ere.config import StoragePostgresConfig
from ere.storage import Cluster, StorageBackend, StoredEntity

logger = logging.getLogger(__name__)


class PostgresStorage(StorageBackend):
    """
    PostgreSQL + pgvector persistent storage for clusters and entity mentions.

    Tables:
        - entities: One row per entity mention, unique on (source_id, request_id, entity_type)
        - clusters: One row per cluster with representative_content and optional embedding
        - cluster_members: Many-to-one relationship from entities to clusters

    The pgvector extension is used for the `embedding` column on clusters,
    enabling vector similarity search for production use cases. If no embeddings
    are provided, the column remains NULL and standard text-based comparison is used.
    """

    def __init__(self, config: StoragePostgresConfig) -> None:
        """
        Initialize the PostgreSQL storage backend.

        Connects to PostgreSQL, ensures the pgvector extension is available,
        and creates tables if they don't exist.

        Args:
            config: PostgreSQL connection and schema configuration.

        Raises:
            ImportError: If psycopg is not installed.
            psycopg.OperationalError: If PostgreSQL is unreachable.
        """
        try:
            import psycopg
        except ImportError as e:
            raise ImportError(
                "psycopg is required for the PostgreSQL storage backend. "
                'Install it with: pip install "psycopg[binary]"'
            ) from e

        self._config = config
        self._conn = psycopg.connect(
            host=config.host,
            port=config.port,
            dbname=config.database,
            user=config.user,
            password=config.password,
            autocommit=True,
        )

        # Ensure pgvector extension and tables exist
        self._ensure_schema()

        logger.info(
            "PostgreSQL storage initialized: %s@%s:%d/%s",
            config.user,
            config.host,
            config.port,
            config.database,
        )

    def _ensure_schema(self) -> None:
        """
        Create the pgvector extension, tables, and indexes if they don't exist.

        Tables:
            - entities: Entity mentions with unique triad constraint and
                        optional embedding vector per entity
            - clusters: Cluster metadata with optional pgvector embedding
                        on the representative content

        Indexes:
            - idx_entities_cluster_id: B-tree on entities.cluster_id (join support)
            - idx_clusters_entity_type: B-tree on clusters.entity_type (filter support)
            - idx_entities_embedding: HNSW cosine index on entities.embedding (ANN search)
            - idx_clusters_embedding: HNSW cosine index on clusters.embedding (ANN search)

        HNSW is chosen over IVFFlat because it requires no training data and
        gives good recall at query time even on small datasets.
        """
        vector_dim = self._config.vector_dimension

        with self._conn.cursor() as cur:
            # Enable pgvector extension (requires superuser or extension already installed)
            cur.execute("CREATE EXTENSION IF NOT EXISTS vector")

            # Entities table: stores all entity mentions with per-entity embeddings
            cur.execute(f"""
                CREATE TABLE IF NOT EXISTS entities (
                    id SERIAL PRIMARY KEY,
                    source_id TEXT NOT NULL,
                    request_id TEXT NOT NULL,
                    entity_type TEXT NOT NULL,
                    content TEXT NOT NULL,
                    content_type TEXT NOT NULL,
                    cluster_id TEXT,
                    parsed_representation TEXT,
                    embedding vector({vector_dim}),
                    CONSTRAINT entity_triad_unique
                        UNIQUE (source_id, request_id, entity_type)
                )
            """)

            # Backward-compat: add embedding column to pre-existing entities tables
            cur.execute(f"""
                ALTER TABLE entities
                ADD COLUMN IF NOT EXISTS embedding vector({vector_dim})
            """)

            # Clusters table: stores cluster metadata and representative embedding
            cur.execute(f"""
                CREATE TABLE IF NOT EXISTS clusters (
                    id SERIAL PRIMARY KEY,
                    cluster_id TEXT NOT NULL UNIQUE,
                    entity_type TEXT NOT NULL,
                    representative_content TEXT,
                    embedding vector({vector_dim})
                )
            """)

            # Backward-compat: add embedding column to pre-existing clusters tables
            cur.execute(f"""
                ALTER TABLE clusters
                ADD COLUMN IF NOT EXISTS embedding vector({vector_dim})
            """)

            # ── B-tree indexes ────────────────────────────────────────────────
            cur.execute("""
                CREATE INDEX IF NOT EXISTS idx_clusters_entity_type
                ON clusters (entity_type)
            """)

            cur.execute("""
                CREATE INDEX IF NOT EXISTS idx_entities_cluster_id
                ON entities (cluster_id)
            """)

            # ── HNSW cosine indexes for embedding-based ANN search ────────────
            # These enable fast approximate nearest-neighbour queries using the
            # <=> (cosine distance) operator without a sequential scan.
            cur.execute("""
                CREATE INDEX IF NOT EXISTS idx_entities_embedding
                ON entities USING hnsw (embedding vector_cosine_ops)
            """)

            cur.execute("""
                CREATE INDEX IF NOT EXISTS idx_clusters_embedding
                ON clusters USING hnsw (embedding vector_cosine_ops)
            """)

    def store_entity(self, entity: StoredEntity) -> None:
        """
        Persist an entity mention, including its embedding vector when present.

        Uses INSERT ... ON CONFLICT for idempotent upsert behaviour.
        """
        embedding_str = str(entity.embedding) if entity.embedding is not None else None
        with self._conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO entities (source_id, request_id, entity_type,
                                      content, content_type, cluster_id,
                                      parsed_representation, embedding)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s::vector)
                ON CONFLICT (source_id, request_id, entity_type)
                DO UPDATE SET
                    content = EXCLUDED.content,
                    content_type = EXCLUDED.content_type,
                    cluster_id = EXCLUDED.cluster_id,
                    parsed_representation = EXCLUDED.parsed_representation,
                    embedding = EXCLUDED.embedding
                """,
                (
                    entity.source_id,
                    entity.request_id,
                    entity.entity_type,
                    entity.content,
                    entity.content_type,
                    entity.cluster_id,
                    entity.parsed_representation,
                    embedding_str,
                ),
            )

    def get_entity(
        self, source_id: str, request_id: str, entity_type: str
    ) -> Optional[StoredEntity]:
        """Retrieve an entity by its identification triad."""
        with self._conn.cursor() as cur:
            cur.execute(
                """
                SELECT source_id, request_id, entity_type, content,
                       content_type, cluster_id, parsed_representation, embedding
                FROM entities
                WHERE source_id = %s AND request_id = %s AND entity_type = %s
                """,
                (source_id, request_id, entity_type),
            )
            row = cur.fetchone()

        if row is None:
            return None

        return StoredEntity(
            source_id=row[0],
            request_id=row[1],
            entity_type=row[2],
            content=row[3],
            content_type=row[4],
            cluster_id=row[5],
            parsed_representation=row[6],
            embedding=list(row[7]) if row[7] is not None else None,
        )

    def get_cluster(self, cluster_id: str) -> Optional[Cluster]:
        """Retrieve a cluster by its ID, including all member entities."""
        with self._conn.cursor() as cur:
            # Get cluster metadata
            cur.execute(
                """
                SELECT cluster_id, entity_type, representative_content
                FROM clusters
                WHERE cluster_id = %s
                """,
                (cluster_id,),
            )
            cluster_row = cur.fetchone()

        if cluster_row is None:
            return None

        # Get cluster members
        members = self._get_cluster_members(cluster_id)

        return Cluster(
            cluster_id=cluster_row[0],
            entity_type=cluster_row[1],
            members=members,
            representative_content=cluster_row[2],
        )

    def get_all_clusters(self, entity_type: Optional[str] = None) -> list[Cluster]:
        """
        Retrieve all clusters, optionally filtered by entity type.

        Note: For large datasets, this loads all clusters into memory.
        Production implementations should add pagination.
        """
        with self._conn.cursor() as cur:
            if entity_type:
                cur.execute(
                    """
                    SELECT cluster_id, entity_type, representative_content
                    FROM clusters
                    WHERE entity_type = %s
                    """,
                    (entity_type,),
                )
            else:
                cur.execute(
                    "SELECT cluster_id, entity_type, representative_content FROM clusters"
                )

            rows = cur.fetchall()

        clusters = []
        for row in rows:
            members = self._get_cluster_members(row[0])
            clusters.append(
                Cluster(
                    cluster_id=row[0],
                    entity_type=row[1],
                    members=members,
                    representative_content=row[2],
                )
            )

        return clusters

    def create_cluster(self, cluster: Cluster) -> None:
        """
        Create a new cluster and associate its initial members.

        Inserts the cluster row and updates member entities' cluster_id.
        """
        with self._conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO clusters (cluster_id, entity_type, representative_content)
                VALUES (%s, %s, %s)
                """,
                (cluster.cluster_id, cluster.entity_type, cluster.representative_content),
            )

        # Associate existing members with this cluster
        for member in cluster.members:
            member.cluster_id = cluster.cluster_id
            self.store_entity(member)

    def add_entity_to_cluster(self, cluster_id: str, entity: StoredEntity,
                             similarity_score: float = 1.0, confidence_score: float = 1.0) -> None:
        """
        Add an entity mention to an existing cluster.

        Updates the entity's cluster_id and refreshes the cluster's
        representative content.
        """
        # Verify cluster exists
        with self._conn.cursor() as cur:
            cur.execute(
                "SELECT cluster_id FROM clusters WHERE cluster_id = %s",
                (cluster_id,),
            )
            if cur.fetchone() is None:
                raise ValueError(f"Cluster not found: {cluster_id}")

            # Update representative content
            cur.execute(
                """
                UPDATE clusters
                SET representative_content = %s
                WHERE cluster_id = %s
                """,
                (entity.content, cluster_id),
            )

        # Update entity's cluster assignment
        entity.cluster_id = cluster_id
        self.store_entity(entity)

    def remove_entity_from_cluster(
        self, cluster_id: str, source_id: str, request_id: str, entity_type: str
    ) -> None:
        """
        Remove an entity mention from a cluster by clearing its cluster_id.

        In the relational model, cluster membership is tracked via the entity's
        cluster_id column. Removing membership means setting cluster_id to NULL.
        """
        with self._conn.cursor() as cur:
            cur.execute(
                """
                UPDATE entities
                SET cluster_id = NULL
                WHERE source_id = %s AND request_id = %s AND entity_type = %s
                  AND cluster_id = %s
                """,
                (source_id, request_id, entity_type, cluster_id),
            )
            if cur.rowcount > 0:
                logger.info(
                    "storage-remove_entity_from_cluster cluster=%.20s entity=%s/%s",
                    cluster_id, source_id, request_id,
                )

    def clear_all(self) -> None:
        """
        Remove all stored data (used for rebuild operations).

        Truncates all tables but preserves schema and indexes.
        """
        with self._conn.cursor() as cur:
            cur.execute("TRUNCATE TABLE entities CASCADE")
            cur.execute("TRUNCATE TABLE clusters CASCADE")

        logger.info("PostgreSQL storage cleared (all tables truncated)")

    def update_cluster_representative(
        self, cluster_id: str, source_id: str, request_id: str,
        content: str, embedding: list[float] | None = None,
        blocking_keys: list[str] | None = None,
    ) -> None:
        """Update representative content and embedding."""
        embedding_str = str(embedding) if embedding is not None else None
        with self._conn.cursor() as cur:
            cur.execute(
                """
                UPDATE clusters
                SET representative_content = %s, embedding = %s::vector
                WHERE cluster_id = %s
                """,
                (content, embedding_str, cluster_id),
            )
        logger.info("storage-update_cluster_representative cluster=%.20s rep=%s/%s", cluster_id, source_id, request_id)

    # ─── pgvector-specific Methods ───────────────────────────────────────────

    def store_cluster_embedding(self, cluster_id: str, embedding: list[float]) -> None:
        """
        Store or update a vector embedding for a cluster.

        This enables pgvector-based similarity search for production ERE
        implementations that use embedding models (e.g., sentence-transformers).

        Args:
            cluster_id: The cluster to update.
            embedding: Vector embedding (must match configured vector_dimension).

        Raises:
            ValueError: If embedding dimension doesn't match configuration.
        """
        expected_dim = self._config.vector_dimension
        if len(embedding) != expected_dim:
            raise ValueError(
                f"Embedding dimension {len(embedding)} doesn't match "
                f"configured dimension {expected_dim}"
            )

        with self._conn.cursor() as cur:
            cur.execute(
                """
                UPDATE clusters
                SET embedding = %s::vector
                WHERE cluster_id = %s
                """,
                (str(embedding), cluster_id),
            )

    def find_similar_clusters(
        self,
        embedding: list[float],
        entity_type: str,
        limit: int = 5,
        exclude_ids: Optional[list[str]] = None,
    ) -> list[tuple[str, float]]:
        """
        Find clusters most similar to the given embedding using pgvector.

        Uses cosine distance (<=> operator) for similarity ranking.
        This is the recommended approach for production ERE implementations
        that generate embeddings from entity content.

        Args:
            embedding: Query vector (must match configured vector_dimension).
            entity_type: Filter clusters by entity type.
            limit: Maximum number of results.
            exclude_ids: Cluster IDs to exclude from results.

        Returns:
            List of (cluster_id, similarity_score) tuples, ordered by similarity.
        """
        exclude_ids = exclude_ids or []

        with self._conn.cursor() as cur:
            if exclude_ids:
                cur.execute(
                    """
                    SELECT cluster_id, 1 - (embedding <=> %s::vector) AS similarity
                    FROM clusters
                    WHERE entity_type = %s
                      AND embedding IS NOT NULL
                      AND cluster_id != ALL(%s)
                    ORDER BY embedding <=> %s::vector
                    LIMIT %s
                    """,
                    (str(embedding), entity_type, exclude_ids, str(embedding), limit),
                )
            else:
                cur.execute(
                    """
                    SELECT cluster_id, 1 - (embedding <=> %s::vector) AS similarity
                    FROM clusters
                    WHERE entity_type = %s
                      AND embedding IS NOT NULL
                    ORDER BY embedding <=> %s::vector
                    LIMIT %s
                    """,
                    (str(embedding), entity_type, str(embedding), limit),
                )

            return [(row[0], float(row[1])) for row in cur.fetchall()]

    # ─── Private Helpers ─────────────────────────────────────────────────────

    def _get_cluster_members(self, cluster_id: str) -> list[StoredEntity]:
        """Retrieve all entity mentions assigned to a cluster."""
        with self._conn.cursor() as cur:
            cur.execute(
                """
                SELECT source_id, request_id, entity_type, content,
                       content_type, cluster_id, parsed_representation, embedding
                FROM entities
                WHERE cluster_id = %s
                """,
                (cluster_id,),
            )
            rows = cur.fetchall()

        return [
            StoredEntity(
                source_id=row[0],
                request_id=row[1],
                entity_type=row[2],
                content=row[3],
                content_type=row[4],
                cluster_id=row[5],
                parsed_representation=row[6],
                embedding=list(row[7]) if row[7] is not None else None,
            )
            for row in rows
        ]
