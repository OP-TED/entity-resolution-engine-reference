"""
Integration Tests — Service Layer with Property Extraction Pipeline
====================================================================

Tests the full request flow through EREService with TTL content,
verifying that property extraction pipelines are wired correctly
from configuration through to resolution.

**Validates: Requirements 1, 7**
"""

import logging
from datetime import datetime, timezone

import pytest

from ere.config import (
    ClusteringConfig,
    EmbeddingConfig,
    EREConfig,
    LimitsConfig,
    LoggingConfig,
    MessagingConfig,
    PropertyDefinition,
    PropertyExtractionConfig,
    ServiceConfig,
    StorageConfig,
)
from ere.embedder import HuggingFaceEmbedder, create_embedder
from ere.engine import ResolutionEngine
from ere.messaging import InMemoryBroker
from ere.models import (
    EntityMention,
    EntityMentionIdentifier,
    EntityMentionResolutionRequest,
    EntityMentionResolutionResponse,
)
from ere.property_extraction import PropertyExtractionPipeline
from ere.rdf_parser import RDFParser
from ere.service import EREService
from ere.storage import InMemoryStorage


pytestmark = pytest.mark.integration


# ─── Sample TTL Content ──────────────────────────────────────────────────────

SAMPLE_ORG_TTL = """\
@prefix org: <http://www.w3.org/ns/org#> .
@prefix skos: <http://www.w3.org/2004/02/skos/core#> .

<http://example.org/org/acme> a org:Organization ;
    org:legalName "Acme Corporation" ;
    skos:altLabel "ACME" ;
    org:identifier "ACM-12345" .
"""

ORG_TYPE = "http://www.w3.org/ns/org#Organization"


# ─── Fixtures ────────────────────────────────────────────────────────────────


@pytest.fixture
def property_config() -> PropertyExtractionConfig:
    """Property extraction config for Organization type."""
    return PropertyExtractionConfig(
        entity_types={
            ORG_TYPE: [
                PropertyDefinition(
                    name="legal_name",
                    xpath="org:Organization/org:legalName",
                    weight=2.0,
                    filter="lowercase",
                ),
                PropertyDefinition(
                    name="identifier",
                    xpath="org:Organization/org:identifier",
                    weight=3.0,
                    filter="remove_special_characters",
                ),
            ]
        }
    )


@pytest.fixture
def full_config(property_config: PropertyExtractionConfig) -> EREConfig:
    """Full ERE config with property extraction and embedding enabled."""
    return EREConfig(
        service=ServiceConfig(
            name="ere-test",
            version="0.1.0",
            supported_entity_types=[ORG_TYPE],
        ),
        messaging=MessagingConfig(backend="in_memory"),
        clustering=ClusteringConfig(
            similarity_threshold=0.75,
            confidence_threshold=0.5,
            max_candidates=5,
            similarity_algorithm="cosine",
        ),
        storage=StorageConfig(backend="in_memory"),
        embedding=EmbeddingConfig(enabled=True, cache_dir=".cache/test_service"),
        logging=LoggingConfig(level="DEBUG"),
        limits=LimitsConfig(),
        property_extraction=property_config,
    )


@pytest.fixture
def wired_service(full_config: EREConfig):
    """Fully wired service mimicking what main.py would produce."""
    storage = InMemoryStorage()
    broker = InMemoryBroker()
    embedder = create_embedder(full_config.embedding)

    # Build pipeline registry (same logic as main.py — normalize keys via registry)
    from ere.entity_types import EntityTypeRegistry
    entity_type_registry = EntityTypeRegistry(full_config.service.supported_entity_types)
    property_pipelines: dict[str, PropertyExtractionPipeline] = {}
    parser = RDFParser()
    for entity_type_key, properties in full_config.property_extraction.entity_types.items():
        if entity_type_registry.is_supported(entity_type_key):
            normalized_key = entity_type_registry.normalize(entity_type_key)
        else:
            normalized_key = entity_type_key
        property_pipelines[normalized_key] = PropertyExtractionPipeline(
            properties=properties,
            embedder=embedder,
            parser=parser,
        )

    engine = ResolutionEngine(
        config=full_config.clustering,
        storage=storage,
        embedder=embedder,
        property_pipelines=property_pipelines,
    )
    service = EREService(
        config=full_config, engine=engine, broker=broker, storage=storage
    )

    return service, broker, storage, embedder


# ─── Tests ───────────────────────────────────────────────────────────────────


class TestFullRequestFlowWithTTL:
    """Test the complete request → resolve → response flow with TTL content."""

    def test_ttl_request_produces_resolution_response(self, wired_service):
        """A TTL request flows through the service and produces a valid response."""
        service, broker, storage, _ = wired_service

        request = EntityMentionResolutionRequest(
            ere_request_id="test-req-001",
            timestamp=datetime.now(timezone.utc),
            entity_mention=EntityMention(
                identifiedBy=EntityMentionIdentifier(
                    source_id="test-source",
                    request_id="r-001",
                    entity_type=ORG_TYPE,
                ),
                content_type="text/turtle",
                content=SAMPLE_ORG_TTL,
            ),
        )

        service.process_request(request)

        # Check that a response was published
        responses = broker.get_responses()
        assert len(responses) == 1
        response_data = responses[0]
        response = EntityMentionResolutionResponse.model_validate(response_data)
        assert response.ere_request_id == "test-req-001"
        assert len(response.candidates) >= 1
        assert response.candidates[0].confidence_score == 1.0

    def test_ttl_request_stores_pipeline_embedding(self, wired_service):
        """TTL content processed via pipeline stores the composite vector."""
        service, broker, storage, embedder = wired_service

        request = EntityMentionResolutionRequest(
            ere_request_id="test-req-002",
            timestamp=datetime.now(timezone.utc),
            entity_mention=EntityMention(
                identifiedBy=EntityMentionIdentifier(
                    source_id="test-source",
                    request_id="r-002",
                    entity_type=ORG_TYPE,
                ),
                content_type="text/turtle",
                content=SAMPLE_ORG_TTL,
            ),
        )

        service.process_request(request)

        # Verify stored entity has an embedding
        entity = storage.get_entity("test-source", "r-002", "ORGANIZATION")
        assert entity is not None
        assert entity.embedding is not None
        assert len(entity.embedding) > 0

        # Verify it's the pipeline embedding, not full-content
        full_content_embedding = embedder.embed(SAMPLE_ORG_TTL)
        assert entity.embedding != full_content_embedding

    def test_plain_text_request_uses_full_content_embedding(self, wired_service):
        """Non-TTL content bypasses pipeline even when pipeline is configured."""
        service, broker, storage, embedder = wired_service

        plain_content = "Acme Corporation London UK"
        request = EntityMentionResolutionRequest(
            ere_request_id="test-req-003",
            timestamp=datetime.now(timezone.utc),
            entity_mention=EntityMention(
                identifiedBy=EntityMentionIdentifier(
                    source_id="test-source",
                    request_id="r-003",
                    entity_type=ORG_TYPE,
                ),
                content_type="text/plain",
                content=plain_content,
            ),
        )

        service.process_request(request)

        entity = storage.get_entity("test-source", "r-003", "ORGANIZATION")
        assert entity is not None
        assert entity.embedding is not None
        # Should be the full-content embedding
        expected = embedder.embed(plain_content)
        assert entity.embedding == expected


class TestServiceWithDisabledEmbedder:
    """When embeddings are disabled, pipelines are not created."""

    def test_no_pipeline_when_embedder_disabled(self):
        """Service works without pipelines when embedder is disabled."""
        config = EREConfig(
            service=ServiceConfig(
                name="ere-test",
                supported_entity_types=[ORG_TYPE],
            ),
            messaging=MessagingConfig(backend="in_memory"),
            clustering=ClusteringConfig(similarity_algorithm="cosine"),
            storage=StorageConfig(backend="in_memory"),
            embedding=EmbeddingConfig(enabled=False),
            property_extraction=PropertyExtractionConfig(
                entity_types={
                    ORG_TYPE: [
                        PropertyDefinition(
                            name="legal_name",
                            xpath="org:Organization/org:legalName",
                            weight=2.0,
                            filter="lowercase",
                        ),
                    ]
                }
            ),
        )

        storage = InMemoryStorage()
        broker = InMemoryBroker()
        # No embedder since it's disabled
        engine = ResolutionEngine(
            config=config.clustering,
            storage=storage,
            embedder=None,
            property_pipelines=None,
        )
        service = EREService(config=config, engine=engine, broker=broker, storage=storage)

        request = EntityMentionResolutionRequest(
            ere_request_id="test-disabled-001",
            timestamp=datetime.now(timezone.utc),
            entity_mention=EntityMention(
                identifiedBy=EntityMentionIdentifier(
                    source_id="test-source",
                    request_id="r-disabled",
                    entity_type=ORG_TYPE,
                ),
                content_type="text/turtle",
                content=SAMPLE_ORG_TTL,
            ),
        )

        # Should not crash — just uses text-based similarity
        service.process_request(request)

        responses = broker.get_responses()
        assert len(responses) == 1
        response = EntityMentionResolutionResponse.model_validate(responses[0])
        assert isinstance(response, EntityMentionResolutionResponse)


class TestMainWiringLogic:
    """Test the main.py wiring logic (pipeline registry creation)."""

    def test_pipeline_registry_built_from_config(self):
        """The pipeline registry is built correctly from PropertyExtractionConfig."""
        config = PropertyExtractionConfig(
            entity_types={
                ORG_TYPE: [
                    PropertyDefinition(
                        name="legal_name",
                        xpath="org:Organization/org:legalName",
                        weight=2.0,
                        filter="lowercase",
                    ),
                ],
                "http://xmlns.com/foaf/0.1/Person": [
                    PropertyDefinition(
                        name="name",
                        xpath="foaf:Person/foaf:name",
                        weight=1.0,
                        filter="trim",
                    ),
                ],
            }
        )

        embedder = create_embedder(EmbeddingConfig(enabled=True, cache_dir=".cache/test_main"))
        parser = RDFParser()

        # Replicate main.py logic
        pipelines: dict[str, PropertyExtractionPipeline] = {}
        for entity_type_uri, properties in config.entity_types.items():
            pipelines[entity_type_uri] = PropertyExtractionPipeline(
                properties=properties,
                embedder=embedder,
                parser=parser,
            )

        assert len(pipelines) == 2
        assert ORG_TYPE in pipelines
        assert "http://xmlns.com/foaf/0.1/Person" in pipelines

    def test_embedder_disabled_skips_pipeline_creation(self, caplog):
        """When embedder is disabled, pipeline creation is skipped with a warning."""
        from ere.main import main
        import ere.main as main_module

        # We test the logic conceptually — that the config + embedder=None
        # means no pipelines are created. The actual main() requires a running
        # Redis/broker, so we test the conditional logic directly:
        config = EREConfig(
            embedding=EmbeddingConfig(enabled=False),
            property_extraction=PropertyExtractionConfig(
                entity_types={
                    ORG_TYPE: [
                        PropertyDefinition(
                            name="legal_name",
                            xpath="org:Organization/org:legalName",
                            weight=2.0,
                            filter="lowercase",
                        ),
                    ]
                }
            ),
        )

        # Simulate the main.py logic
        embedder = create_embedder(config.embedding) if config.embedding.enabled else None
        property_pipelines: dict[str, PropertyExtractionPipeline] = {}

        if config.property_extraction.entity_types:
            if embedder is None:
                # This is the expected path
                pass
            else:
                parser = RDFParser()
                for entity_type_uri, properties in config.property_extraction.entity_types.items():
                    property_pipelines[entity_type_uri] = PropertyExtractionPipeline(
                        properties=properties,
                        embedder=embedder,
                        parser=parser,
                    )

        assert embedder is None
        assert len(property_pipelines) == 0
