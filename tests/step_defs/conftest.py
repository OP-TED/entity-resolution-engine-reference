"""
BDD Step Definitions — Shared Fixtures
=======================================

Provides fixtures specific to BDD step definitions, including
a fully wired ERE service context for scenario execution.
"""

import pytest

from ere.config import (
    ClusteringConfig,
    EREConfig,
    LimitsConfig,
    MessagingConfig,
    ServiceConfig,
    StorageConfig,
)
from ere.engine import ResolutionEngine
from ere.messaging import InMemoryBroker
from ere.service import EREService
from ere.storage import InMemoryStorage


@pytest.fixture
def ere_context():
    """
    Provide a complete ERE service context for BDD scenarios.

    Returns a mutable namespace object that step definitions can use
    to share state across Given/When/Then steps.
    """

    class EREContext:
        def __init__(self):
            self.config = EREConfig(
                service=ServiceConfig(
                    name="ere-bdd-test",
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
                limits=LimitsConfig(max_content_size=1024),  # Small limit for testing
            )
            self.storage = InMemoryStorage()
            self.broker = InMemoryBroker()
            self.engine = ResolutionEngine(
                config=self.config.clustering, storage=self.storage
            )
            self.service = EREService(
                config=self.config,
                engine=self.engine,
                broker=self.broker,
                storage=self.storage,
            )
            # State shared across steps
            self.last_response: dict | None = None
            self.first_response: dict | None = None
            self.last_request_id: str | None = None

    return EREContext()
