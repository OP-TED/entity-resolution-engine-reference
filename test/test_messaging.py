"""
Unit Tests — Messaging Layer
==============================

Tests polymorphic message deserialization via the discriminated union,
verifying that the broker correctly routes different message types.
"""

import pytest

from ere.messaging import InMemoryBroker
from ere.models import (
    EntityMentionResolutionRequest,
    FullRebuildRequest,
)


pytestmark = pytest.mark.unit


class TestInMemoryBrokerPolymorphicConsume:
    """Tests that consume_request() returns the correct type based on the 'type' discriminator."""

    def test_consume_resolution_request(self):
        """A well-formed EntityMentionResolutionRequest is deserialized correctly."""
        broker = InMemoryBroker()
        broker.enqueue_request({
            "type": "EntityMentionResolutionRequest",
            "ere_request_id": "req-001",
            "entity_mention": {
                "identifiedBy": {
                    "source_id": "src",
                    "request_id": "r1",
                    "entity_type": "ORGANIZATION",
                },
                "content_type": "text/turtle",
                "content": "<data>",
            },
        })

        message = broker.consume_request()
        assert isinstance(message, EntityMentionResolutionRequest)
        assert message.ere_request_id == "req-001"
        assert message.entity_mention.identifier.source_id == "src"

    def test_consume_full_rebuild_request(self):
        """A FullRebuildRequest is deserialized and returned as the correct type."""
        broker = InMemoryBroker()
        broker.enqueue_request({
            "type": "FullRebuildRequest",
            "ere_request_id": "rebuild-001",
        })

        message = broker.consume_request()
        assert isinstance(message, FullRebuildRequest)
        assert message.ere_request_id == "rebuild-001"

    def test_consume_full_rebuild_with_timestamp(self):
        """A FullRebuildRequest with optional timestamp field works."""
        broker = InMemoryBroker()
        broker.enqueue_request({
            "type": "FullRebuildRequest",
            "ere_request_id": "rebuild-002",
            "timestamp": "2026-06-30T12:00:00Z",
        })

        message = broker.consume_request()
        assert isinstance(message, FullRebuildRequest)
        assert message.timestamp is not None

    def test_consume_unknown_type_returns_none(self):
        """An unknown message type does not crash — returns None."""
        broker = InMemoryBroker()
        broker.enqueue_request({
            "type": "SomeUnknownMessageType",
            "ere_request_id": "unknown-001",
        })

        message = broker.consume_request()
        assert message is None

    def test_consume_malformed_message_returns_none(self):
        """A malformed message (missing required fields) returns None."""
        broker = InMemoryBroker()
        broker.enqueue_request({"garbage": True})

        message = broker.consume_request()
        assert message is None

    def test_consume_empty_queue_returns_none(self):
        """An empty queue returns None immediately."""
        broker = InMemoryBroker()
        assert broker.consume_request() is None

    def test_consume_multiple_message_types_in_order(self):
        """Multiple messages of different types are consumed in FIFO order."""
        broker = InMemoryBroker()
        broker.enqueue_request({
            "type": "EntityMentionResolutionRequest",
            "ere_request_id": "req-001",
            "entity_mention": {
                "identifiedBy": {
                    "source_id": "src",
                    "request_id": "r1",
                    "entity_type": "ORGANIZATION",
                },
                "content_type": "text/plain",
                "content": "data",
            },
        })
        broker.enqueue_request({
            "type": "FullRebuildRequest",
            "ere_request_id": "rebuild-001",
        })

        first = broker.consume_request()
        second = broker.consume_request()

        assert isinstance(first, EntityMentionResolutionRequest)
        assert isinstance(second, FullRebuildRequest)

    def test_consume_resolution_request_missing_entity_mention_returns_none(self):
        """A resolution request missing the entity_mention field returns None."""
        broker = InMemoryBroker()
        broker.enqueue_request({
            "type": "EntityMentionResolutionRequest",
            "ere_request_id": "req-bad",
            # missing entity_mention
        })

        message = broker.consume_request()
        assert message is None



class TestProcessRebuild:
    """Integration tests for the FullRebuildRequest → FullRebuildResponse flow."""

    def _make_service(self):
        """Create a minimal wired service for rebuild testing."""
        from ere.config import EREConfig, ClusteringConfig, MessagingConfig, StorageConfig, ServiceConfig
        from ere.engine import ResolutionEngine
        from ere.storage import InMemoryStorage, Cluster, ClusterMember, StoredEntity

        config = EREConfig(
            service=ServiceConfig(
                supported_entity_types=["http://www.w3.org/ns/org#Organization"],
            ),
            messaging=MessagingConfig(backend="in_memory"),
            clustering=ClusteringConfig(similarity_algorithm="cosine"),
            storage=StorageConfig(backend="in_memory"),
        )
        storage = InMemoryStorage()
        broker = InMemoryBroker()
        engine = ResolutionEngine(config=config.clustering, storage=storage)

        from ere.service import EREService
        service = EREService(config=config, engine=engine, broker=broker, storage=storage)
        return service, broker, storage

    def test_rebuild_clears_storage(self):
        """After rebuild, all clusters and entities are removed."""
        from ere.storage import StoredEntity, Cluster, ClusterMember

        service, broker, storage = self._make_service()

        # Pre-populate storage
        entity = StoredEntity(
            source_id="src", request_id="r1",
            entity_type="http://www.w3.org/ns/org#Organization",
            content="data", content_type="text/plain", cluster_id="c1",
        )
        storage.store_entity(entity)
        cluster = Cluster(
            cluster_id="c1",
            entity_type="http://www.w3.org/ns/org#Organization",
            members=[ClusterMember(source_id="src", request_id="r1",
                                   entity_type="http://www.w3.org/ns/org#Organization")],
        )
        storage.create_cluster(cluster)

        # Verify data is present
        assert storage.get_cluster("c1") is not None
        assert storage.get_entity("src", "r1", "http://www.w3.org/ns/org#Organization") is not None

        # Send rebuild request
        rebuild = FullRebuildRequest(ere_request_id="rebuild-001")
        service.process_rebuild(rebuild)

        # Storage should be empty
        assert storage.get_cluster("c1") is None
        assert storage.get_entity("src", "r1", "http://www.w3.org/ns/org#Organization") is None
        assert storage.get_all_clusters() == []

    def test_rebuild_publishes_response(self):
        """Rebuild publishes a FullRebuildResponse with matching ere_request_id."""
        service, broker, storage = self._make_service()

        rebuild = FullRebuildRequest(ere_request_id="rebuild-042")
        service.process_rebuild(rebuild)

        responses = broker.get_responses()
        assert len(responses) == 1

        resp = responses[0]
        assert resp["type"] == "FullRebuildResponse"
        assert resp["ere_request_id"] == "rebuild-042"
        assert resp["status"] == "acknowledged"

    def test_rebuild_response_has_timestamp(self):
        """Rebuild response includes an ISO-8601 timestamp."""
        service, broker, storage = self._make_service()

        rebuild = FullRebuildRequest(ere_request_id="rebuild-ts")
        service.process_rebuild(rebuild)

        resp = broker.get_responses()[0]
        assert resp["timestamp"] is not None

    def test_rebuild_on_empty_storage_still_acknowledges(self):
        """Rebuild on already-empty storage still publishes acknowledgment."""
        service, broker, storage = self._make_service()

        rebuild = FullRebuildRequest(ere_request_id="rebuild-empty")
        service.process_rebuild(rebuild)

        responses = broker.get_responses()
        assert len(responses) == 1
        assert responses[0]["status"] == "acknowledged"



class TestEntityTypeNormalization:
    """Integration tests verifying entity_type format acceptance."""

    def _make_service(self):
        """Create service with short-name config (production-like)."""
        from ere.config import EREConfig, ClusteringConfig, MessagingConfig, StorageConfig, ServiceConfig
        from ere.engine import ResolutionEngine
        from ere.storage import InMemoryStorage
        from ere.service import EREService

        config = EREConfig(
            service=ServiceConfig(
                supported_entity_types=["ORGANIZATION", "PERSON"],
            ),
            messaging=MessagingConfig(backend="in_memory"),
            clustering=ClusteringConfig(similarity_algorithm="cosine"),
            storage=StorageConfig(backend="in_memory"),
        )
        storage = InMemoryStorage()
        broker = InMemoryBroker()
        engine = ResolutionEngine(config=config.clustering, storage=storage)
        service = EREService(config=config, engine=engine, broker=broker, storage=storage)
        return service, broker, storage

    def test_short_name_entity_type_resolves(self):
        """A request with entity_type='ORGANIZATION' resolves successfully."""
        from ere.models import EntityMentionResolutionRequest, EntityMention, EntityMentionIdentifier

        service, broker, storage = self._make_service()

        request = EntityMentionResolutionRequest(
            ere_request_id="norm-001",
            entity_mention=EntityMention(
                identifiedBy=EntityMentionIdentifier(
                    source_id="src", request_id="r1", entity_type="ORGANIZATION",
                ),
                content_type="text/plain",
                content="Acme Corp",
            ),
        )
        service.process_request(request)

        responses = broker.get_responses()
        assert len(responses) == 1
        assert responses[0]["type"] == "EntityMentionResolutionResponse"
        assert responses[0]["entity_mention_id"]["entity_type"] == "ORGANIZATION"

    def test_full_uri_entity_type_resolves(self):
        """A request with full URI entity_type resolves successfully (normalized)."""
        from ere.models import EntityMentionResolutionRequest, EntityMention, EntityMentionIdentifier

        service, broker, storage = self._make_service()

        request = EntityMentionResolutionRequest(
            ere_request_id="norm-002",
            entity_mention=EntityMention(
                identifiedBy=EntityMentionIdentifier(
                    source_id="src", request_id="r2",
                    entity_type="http://www.w3.org/ns/org#Organization",
                ),
                content_type="text/plain",
                content="Beta Corp",
            ),
        )
        service.process_request(request)

        responses = broker.get_responses()
        assert len(responses) == 1
        assert responses[0]["type"] == "EntityMentionResolutionResponse"
        # Response echoes the normalized form
        assert responses[0]["entity_mention_id"]["entity_type"] == "ORGANIZATION"

    def test_unsupported_type_returns_error(self):
        """An unsupported entity_type (neither format) returns an error."""
        from ere.models import EntityMentionResolutionRequest, EntityMention, EntityMentionIdentifier

        service, broker, storage = self._make_service()

        request = EntityMentionResolutionRequest(
            ere_request_id="norm-003",
            entity_mention=EntityMention(
                identifiedBy=EntityMentionIdentifier(
                    source_id="src", request_id="r3",
                    entity_type="http://example.org/UnknownType",
                ),
                content_type="text/plain",
                content="Unknown",
            ),
        )
        service.process_request(request)

        responses = broker.get_responses()
        assert len(responses) == 1
        assert responses[0]["type"] == "EREErrorResponse"
        assert "UnsupportedEntityType" in responses[0]["error_type"]

    def test_both_formats_produce_same_cluster(self):
        """Same content submitted with short name and full URI end up in same cluster."""
        from ere.models import EntityMentionResolutionRequest, EntityMention, EntityMentionIdentifier
        from ere.storage import Cluster, ClusterMember, StoredEntity

        service, broker, storage = self._make_service()

        # First request with short name
        req1 = EntityMentionResolutionRequest(
            ere_request_id="norm-004a",
            entity_mention=EntityMention(
                identifiedBy=EntityMentionIdentifier(
                    source_id="src", request_id="r4a", entity_type="ORGANIZATION",
                ),
                content_type="text/plain",
                content="Gamma Corp, London, UK, technology, +44 1234567890",
            ),
        )
        service.process_request(req1)

        # Second request with full URI — same content
        req2 = EntityMentionResolutionRequest(
            ere_request_id="norm-004b",
            entity_mention=EntityMention(
                identifiedBy=EntityMentionIdentifier(
                    source_id="src", request_id="r4b",
                    entity_type="http://www.w3.org/ns/org#Organization",
                ),
                content_type="text/plain",
                content="Gamma Corp, London, UK, technology, +44 1234567890",
            ),
        )
        service.process_request(req2)

        responses = broker.get_responses()
        assert len(responses) == 2
        # Both should be resolution responses (not errors)
        assert responses[0]["type"] == "EntityMentionResolutionResponse"
        assert responses[1]["type"] == "EntityMentionResolutionResponse"
        # Both should reference the same cluster
        cluster_1 = responses[0]["candidates"][0]["cluster_id"]
        cluster_2 = responses[1]["candidates"][0]["cluster_id"]
        assert cluster_1 == cluster_2
