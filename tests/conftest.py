"""
Shared Test Fixtures
====================

Provides reusable pytest fixtures for all test modules.
Configures the ERE service with in-memory backends for fast, isolated testing.
"""

import pytest

from ere.config import EREConfig, ClusteringConfig, MessagingConfig, StorageConfig, ServiceConfig
from ere.engine import ResolutionEngine
from ere.messaging import InMemoryBroker
from ere.service import EREService
from ere.storage import InMemoryStorage


@pytest.fixture
def config() -> EREConfig:
    """Provide a test configuration with in-memory backends and relaxed thresholds."""
    return EREConfig(
        service=ServiceConfig(
            name="ere-test",
            version="0.1.0",
            supported_entity_types=[
                "http://www.w3.org/ns/org#Organization",
                "http://xmlns.com/foaf/0.1/Person",
            ],
        ),
        messaging=MessagingConfig(backend="in_memory"),
        clustering=ClusteringConfig(
            similarity_threshold=0.75,
            confidence_threshold=0.5,
            max_candidates=5,
            similarity_algorithm="cosine",
        ),
        storage=StorageConfig(backend="in_memory"),
    )


@pytest.fixture
def storage() -> InMemoryStorage:
    """Provide a fresh in-memory storage backend."""
    return InMemoryStorage()


@pytest.fixture
def broker() -> InMemoryBroker:
    """Provide a fresh in-memory message broker."""
    return InMemoryBroker()


@pytest.fixture
def engine(config: EREConfig, storage: InMemoryStorage) -> ResolutionEngine:
    """Provide a resolution engine wired to in-memory storage."""
    return ResolutionEngine(config=config.clustering, storage=storage)


@pytest.fixture
def service(
    config: EREConfig,
    engine: ResolutionEngine,
    broker: InMemoryBroker,
    storage: InMemoryStorage,
) -> EREService:
    """Provide a fully wired ERE service for integration testing."""
    return EREService(config=config, engine=engine, broker=broker, storage=storage)
