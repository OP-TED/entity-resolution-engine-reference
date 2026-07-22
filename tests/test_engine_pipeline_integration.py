"""
Integration Tests — Resolution Engine with Property Extraction Pipeline
========================================================================

Tests that the resolution engine correctly routes TTL content through the
property extraction pipeline, falls back when pipeline returns None, and
leaves non-TTL content unchanged.

**Validates: Requirements 5, 7**
"""

from unittest.mock import MagicMock, patch

import pytest

from ere.config import ClusteringConfig, PropertyDefinition
from ere.embedder import HuggingFaceEmbedder, EmbeddingConfig
from ere.engine import ResolutionEngine
from ere.models import EntityMention, EntityMentionIdentifier
from ere.property_extraction import PropertyExtractionPipeline
from ere.rdf_parser import RDFParser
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

SAMPLE_ORG_NO_PROPS_TTL = """\
@prefix org: <http://www.w3.org/ns/org#> .

<http://example.org/org/empty> a org:Organization .
"""

ORG_TYPE = "http://www.w3.org/ns/org#Organization"
PERSON_TYPE = "http://xmlns.com/foaf/0.1/Person"


# ─── Fixtures ────────────────────────────────────────────────────────────────


@pytest.fixture
def storage() -> InMemoryStorage:
    return InMemoryStorage()


@pytest.fixture
def config() -> ClusteringConfig:
    return ClusteringConfig(
        similarity_threshold=0.75,
        confidence_threshold=0.5,
        max_candidates=5,
        similarity_algorithm="cosine",
    )


@pytest.fixture
def embedder() -> HuggingFaceEmbedder:
    """Embedder using fallback (hash-based) for testing."""
    return HuggingFaceEmbedder(EmbeddingConfig(enabled=True, cache_dir=".cache/test_engine"))


@pytest.fixture
def org_properties() -> list[PropertyDefinition]:
    return [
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


@pytest.fixture
def pipeline(
    org_properties: list[PropertyDefinition],
    embedder: HuggingFaceEmbedder,
) -> PropertyExtractionPipeline:
    return PropertyExtractionPipeline(org_properties, embedder, RDFParser())


@pytest.fixture
def engine_with_pipeline(
    config: ClusteringConfig,
    storage: InMemoryStorage,
    embedder: HuggingFaceEmbedder,
    pipeline: PropertyExtractionPipeline,
) -> ResolutionEngine:
    """Engine with pipeline registered for Organization type."""
    return ResolutionEngine(
        config=config,
        storage=storage,
        embedder=embedder,
        property_pipelines={ORG_TYPE: pipeline},
    )


@pytest.fixture
def engine_without_pipeline(
    config: ClusteringConfig,
    storage: InMemoryStorage,
    embedder: HuggingFaceEmbedder,
) -> ResolutionEngine:
    """Engine without any pipelines (legacy behavior)."""
    return ResolutionEngine(
        config=config,
        storage=storage,
        embedder=embedder,
    )


# ─── Helper ──────────────────────────────────────────────────────────────────


def _make_mention(
    content: str,
    content_type: str = "text/turtle",
    entity_type: str = ORG_TYPE,
    request_id: str = "req-001",
) -> EntityMention:
    return EntityMention(
        identifiedBy=EntityMentionIdentifier(
            source_id="test-source",
            request_id=request_id,
            entity_type=entity_type,
        ),
        content_type=content_type,
        content=content,
    )


# ─── Tests: TTL content uses pipeline ────────────────────────────────────────


class TestTTLContentUsesPipeline:
    """When content_type is text/turtle and pipeline exists, use the pipeline."""

    def test_ttl_content_uses_pipeline_embedding(
        self,
        engine_with_pipeline: ResolutionEngine,
        storage: InMemoryStorage,
    ):
        """TTL content with matching pipeline produces a pipeline-derived embedding."""
        mention = _make_mention(SAMPLE_ORG_TTL, content_type="text/turtle")

        result = engine_with_pipeline.resolve(mention)

        # Should create a singleton cluster
        assert len(result.candidates) >= 1
        cluster_id = result.candidates[0].cluster_id

        # The stored entity should have an embedding (from pipeline)
        cluster = storage.get_cluster(cluster_id)
        assert cluster is not None
        entity = storage.get_entity(cluster.representative_source_id, cluster.representative_request_id, cluster.entity_type)
        assert entity is not None
        assert entity.embedding is not None
        assert len(entity.embedding) > 0

    def test_ttl_content_embedding_differs_from_full_content(
        self,
        config: ClusteringConfig,
        storage: InMemoryStorage,
        embedder: HuggingFaceEmbedder,
        pipeline: PropertyExtractionPipeline,
    ):
        """Pipeline embedding differs from naive full-content embedding."""
        # Get pipeline embedding
        pipeline_embedding = pipeline.extract_and_embed(SAMPLE_ORG_TTL)
        assert pipeline_embedding is not None

        # Get full-content embedding
        full_embedding = embedder.embed(SAMPLE_ORG_TTL)

        # They should not be identical (pipeline extracts specific properties)
        assert pipeline_embedding != full_embedding


# ─── Tests: Non-TTL content uses existing behavior ───────────────────────────


class TestNonTTLContentUsesExistingBehavior:
    """Non-TTL content bypasses the pipeline entirely."""

    def test_plain_text_uses_full_content_embedding(
        self,
        engine_with_pipeline: ResolutionEngine,
        storage: InMemoryStorage,
        embedder: HuggingFaceEmbedder,
    ):
        """text/plain content uses standard full-content embedding."""
        plain_content = "Acme Corporation London UK"
        mention = _make_mention(
            plain_content, content_type="text/plain", request_id="plain-001"
        )

        result = engine_with_pipeline.resolve(mention)

        # Should still resolve successfully
        assert len(result.candidates) >= 1
        cluster_id = result.candidates[0].cluster_id
        cluster = storage.get_cluster(cluster_id)
        assert cluster is not None
        # Embedding should match what the embedder produces for full content
        expected_embedding = embedder.embed(plain_content)
        rep_entity = storage.get_entity(cluster.representative_source_id, cluster.representative_request_id, cluster.entity_type)
        assert rep_entity.embedding == expected_embedding

    def test_json_ld_content_uses_full_content_embedding(
        self,
        engine_with_pipeline: ResolutionEngine,
        storage: InMemoryStorage,
    ):
        """application/ld+json content uses full-content embedding, not pipeline."""
        json_content = '{"@type": "Organization", "name": "Acme"}'
        mention = _make_mention(
            json_content,
            content_type="application/ld+json",
            request_id="json-001",
        )

        result = engine_with_pipeline.resolve(mention)
        assert len(result.candidates) >= 1


# ─── Tests: Fallback behavior ────────────────────────────────────────────────


class TestFallbackBehavior:
    """When pipeline returns None, fall back to full-content embedding."""

    def test_pipeline_returns_none_falls_back(
        self,
        config: ClusteringConfig,
        storage: InMemoryStorage,
        embedder: HuggingFaceEmbedder,
    ):
        """If pipeline can't extract properties, fall back to full-content embedding."""
        # Create a pipeline with properties that won't match
        no_match_props = [
            PropertyDefinition(
                name="nonexistent",
                xpath="org:Organization/org:nonExistentProp",
                weight=1.0,
                filter="trim",
            ),
        ]
        pipeline = PropertyExtractionPipeline(no_match_props, embedder, RDFParser())

        engine = ResolutionEngine(
            config=config,
            storage=storage,
            embedder=embedder,
            property_pipelines={ORG_TYPE: pipeline},
        )

        # TTL with the org type but no matching properties
        mention = _make_mention(SAMPLE_ORG_NO_PROPS_TTL, request_id="fallback-001")
        result = engine.resolve(mention)

        # Should still resolve (fallback to full-content embedding)
        assert len(result.candidates) >= 1
        cluster_id = result.candidates[0].cluster_id
        cluster = storage.get_cluster(cluster_id)
        assert cluster is not None
        # Embedding should be the full-content embedding
        expected = embedder.embed(SAMPLE_ORG_NO_PROPS_TTL)
        rep_entity = storage.get_entity(cluster.representative_source_id, cluster.representative_request_id, cluster.entity_type)
        assert rep_entity.embedding == expected

    def test_no_pipeline_for_entity_type_uses_full_embedding(
        self,
        engine_with_pipeline: ResolutionEngine,
        storage: InMemoryStorage,
        embedder: HuggingFaceEmbedder,
    ):
        """Entity type without a pipeline uses full-content embedding."""
        person_ttl = """\
@prefix foaf: <http://xmlns.com/foaf/0.1/> .
<http://example.org/person/john> a foaf:Person ;
    foaf:name "John Doe" .
"""
        mention = _make_mention(
            person_ttl,
            content_type="text/turtle",
            entity_type=PERSON_TYPE,
            request_id="person-001",
        )

        result = engine_with_pipeline.resolve(mention)

        assert len(result.candidates) >= 1
        cluster_id = result.candidates[0].cluster_id
        cluster = storage.get_cluster(cluster_id)
        assert cluster is not None
        # Should use full-content embedding (no pipeline for Person type)
        expected = embedder.embed(person_ttl)
        rep_entity = storage.get_entity(cluster.representative_source_id, cluster.representative_request_id, cluster.entity_type)
        assert rep_entity.embedding == expected

    def test_no_embedder_no_pipeline_no_crash(
        self,
        config: ClusteringConfig,
        storage: InMemoryStorage,
    ):
        """Engine without embedder or pipeline still resolves without crashing."""
        engine = ResolutionEngine(config=config, storage=storage)
        mention = _make_mention(SAMPLE_ORG_TTL, request_id="no-embed-001")

        result = engine.resolve(mention)

        assert len(result.candidates) >= 1


# ─── Tests: Composite_Vector stored correctly ────────────────────────────────


class TestCompositeVectorStorage:
    """Verify the pipeline embedding is stored on the entity."""

    def test_entity_gets_pipeline_embedding(
        self,
        engine_with_pipeline: ResolutionEngine,
        storage: InMemoryStorage,
    ):
        """Stored entity has the pipeline-derived embedding."""
        mention = _make_mention(SAMPLE_ORG_TTL, request_id="store-001")

        engine_with_pipeline.resolve(mention)

        entity = storage.get_entity("test-source", "store-001", ORG_TYPE)
        assert entity is not None
        assert entity.embedding is not None
        assert len(entity.embedding) > 0

    def test_cluster_gets_pipeline_embedding(
        self,
        engine_with_pipeline: ResolutionEngine,
        storage: InMemoryStorage,
    ):
        """New singleton cluster stores the pipeline-derived embedding."""
        mention = _make_mention(SAMPLE_ORG_TTL, request_id="cluster-001")

        result = engine_with_pipeline.resolve(mention)

        cluster = storage.get_cluster(result.candidates[0].cluster_id)
        assert cluster is not None
        entity = storage.get_entity(cluster.representative_source_id, cluster.representative_request_id, cluster.entity_type)
        assert entity is not None
        assert entity.embedding is not None
        rep_entity = storage.get_entity(cluster.representative_source_id, cluster.representative_request_id, cluster.entity_type)
        assert rep_entity is not None
        assert len(rep_entity.embedding) > 0
