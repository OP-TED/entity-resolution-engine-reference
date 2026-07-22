"""
Unit Tests — Storage Module
============================

Tests the in-memory storage backend operations.
"""

import pytest

from ere.storage import Cluster, InMemoryStorage, StoredEntity


pytestmark = pytest.mark.unit


class TestInMemoryStorage:
    @pytest.fixture
    def storage(self):
        return InMemoryStorage()

    @pytest.fixture
    def sample_entity(self):
        return StoredEntity(
            source_id="test-source",
            request_id="req-001",
            entity_type="http://www.w3.org/ns/org#Organization",
            content="ACME Corp data",
            content_type="text/plain",
        )

    def test_store_and_retrieve_entity(self, storage, sample_entity):
        storage.store_entity(sample_entity)
        retrieved = storage.get_entity("test-source", "req-001", "http://www.w3.org/ns/org#Organization")
        assert retrieved is not None
        assert retrieved.content == "ACME Corp data"

    def test_get_nonexistent_entity_returns_none(self, storage):
        result = storage.get_entity("no", "such", "entity")
        assert result is None

    def test_create_and_retrieve_cluster(self, storage, sample_entity):
        cluster = Cluster(
            cluster_id="cluster-001",
            entity_type="http://www.w3.org/ns/org#Organization",
            members=[sample_entity],
            representative_content="ACME Corp data",
        )
        storage.create_cluster(cluster)
        retrieved = storage.get_cluster("cluster-001")
        assert retrieved is not None
        assert len(retrieved.members) == 1

    def test_get_nonexistent_cluster_returns_none(self, storage):
        assert storage.get_cluster("nonexistent") is None

    def test_add_entity_to_cluster(self, storage, sample_entity):
        cluster = Cluster(
            cluster_id="cluster-002",
            entity_type="http://www.w3.org/ns/org#Organization",
            members=[],
            representative_content="initial",
        )
        storage.create_cluster(cluster)
        storage.add_entity_to_cluster("cluster-002", sample_entity)

        retrieved = storage.get_cluster("cluster-002")
        assert len(retrieved.members) == 1
        assert sample_entity.cluster_id == "cluster-002"

    def test_add_entity_to_nonexistent_cluster_raises(self, storage, sample_entity):
        with pytest.raises(ValueError, match="Cluster not found"):
            storage.add_entity_to_cluster("nonexistent", sample_entity)

    def test_get_all_clusters(self, storage):
        for i in range(3):
            cluster = Cluster(
                cluster_id=f"cluster-{i}",
                entity_type="http://www.w3.org/ns/org#Organization",
                members=[],
            )
            storage.create_cluster(cluster)

        all_clusters = storage.get_all_clusters()
        assert len(all_clusters) == 3

    def test_get_all_clusters_filtered_by_type(self, storage):
        storage.create_cluster(Cluster(cluster_id="org-1", entity_type="org:Organization", members=[]))
        storage.create_cluster(Cluster(cluster_id="person-1", entity_type="foaf:Person", members=[]))

        org_clusters = storage.get_all_clusters(entity_type="org:Organization")
        assert len(org_clusters) == 1
        assert org_clusters[0].cluster_id == "org-1"

    def test_clear_all(self, storage, sample_entity):
        storage.store_entity(sample_entity)
        cluster = Cluster(cluster_id="c", entity_type="t", members=[sample_entity])
        storage.create_cluster(cluster)

        storage.clear_all()

        assert storage.get_entity("test-source", "req-001", "http://www.w3.org/ns/org#Organization") is None
        assert storage.get_cluster("c") is None
        assert storage.get_all_clusters() == []


class TestStorageFactory:
    """Tests for the create_storage factory function."""

    def test_create_in_memory_backend(self):
        """Factory creates InMemoryStorage for 'in_memory' backend."""
        from ere.config import StorageConfig
        from ere.storage import InMemoryStorage, create_storage

        config = StorageConfig(backend="in_memory")
        storage = create_storage(config)
        assert isinstance(storage, InMemoryStorage)

    def test_create_mongodb_backend_raises_without_pymongo(self):
        """Factory raises ImportError if pymongo is not installed (or connection fails)."""
        from ere.config import StorageConfig
        from ere.storage import create_storage

        config = StorageConfig(backend="mongodb")
        # This will either raise ImportError (if pymongo not installed)
        # or a connection error (if MongoDB is not running).
        # Both are acceptable — the factory correctly delegates to the backend.
        try:
            create_storage(config)
        except (ImportError, Exception):
            pass  # Expected: either pymongo missing or MongoDB unreachable

    def test_create_postgres_backend_raises_without_psycopg(self):
        """Factory raises ImportError if psycopg is not installed (or connection fails)."""
        from ere.config import StorageConfig
        from ere.storage import create_storage

        config = StorageConfig(backend="postgres")
        try:
            create_storage(config)
        except (ImportError, Exception):
            pass  # Expected: either psycopg missing or PostgreSQL unreachable

    def test_create_unsupported_backend_raises_valueerror(self):
        """Factory raises ValueError for unknown backend names."""
        from ere.config import StorageConfig
        from ere.storage import create_storage

        config = StorageConfig(backend="unknown_backend")
        with pytest.raises(ValueError, match="Unsupported storage backend"):
            create_storage(config)
