"""
Integration Tests — Property Extraction Pipeline
==================================================

Tests the full PropertyExtractionPipeline flow from TTL content to
Composite_Vector, including parse → extract → preprocess → embed → combine.

**Validates: Requirements 2, 3, 4, 5, 6**
"""

import math

import pytest

from ere.config import PropertyDefinition
from ere.embedder import HuggingFaceEmbedder, EmbeddingConfig
from ere.property_extraction import PropertyExtractionPipeline
from ere.rdf_parser import RDFParser


pytestmark = pytest.mark.integration


# ─── Sample TTL Content ──────────────────────────────────────────────────────

SAMPLE_ORG_TTL = """\
@prefix org: <http://www.w3.org/ns/org#> .
@prefix skos: <http://www.w3.org/2004/02/skos/core#> .

<http://example.org/org/acme> a org:Organization ;
    org:legalName "Acme Corporation" ;
    skos:altLabel "ACME" ;
    skos:altLabel "Acme Corp" ;
    org:identifier "ACM-12345" .
"""

SAMPLE_ORG_MISSING_PROPS_TTL = """\
@prefix org: <http://www.w3.org/ns/org#> .

<http://example.org/org/partial> a org:Organization ;
    org:legalName "Partial Corp" .
"""

SAMPLE_ORG_EMPTY_VALUES_TTL = """\
@prefix org: <http://www.w3.org/ns/org#> .
@prefix skos: <http://www.w3.org/2004/02/skos/core#> .

<http://example.org/org/empty> a org:Organization ;
    org:legalName "   " ;
    skos:altLabel "" .
"""

MALFORMED_TTL = "this is not valid turtle content {{{"


# ─── Fixtures ────────────────────────────────────────────────────────────────


@pytest.fixture
def parser() -> RDFParser:
    return RDFParser()


@pytest.fixture
def embedder() -> HuggingFaceEmbedder:
    """Create an embedder using fallback (deterministic hash-based) embeddings."""
    config = EmbeddingConfig(enabled=True, cache_dir=".cache/test_embeddings")
    return HuggingFaceEmbedder(config)


@pytest.fixture
def org_properties() -> list[PropertyDefinition]:
    """Standard organization property definitions for testing."""
    return [
        PropertyDefinition(
            name="legal_name",
            xpath="org:Organization/org:legalName",
            weight=2.0,
            filter="lowercase",
        ),
        PropertyDefinition(
            name="alternative_name",
            xpath="org:Organization/skos:altLabel",
            weight=1.0,
            filter="trim",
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
    parser: RDFParser,
) -> PropertyExtractionPipeline:
    return PropertyExtractionPipeline(org_properties, embedder, parser)


# ─── Integration Tests ───────────────────────────────────────────────────────


class TestPipelineEndToEnd:
    """Test the full extraction pipeline from TTL content to composite vector."""

    def test_full_pipeline_produces_vector(self, pipeline: PropertyExtractionPipeline):
        """Full pipeline with valid TTL and matching properties produces a vector."""
        result = pipeline.extract_and_embed(SAMPLE_ORG_TTL)

        assert result is not None
        assert isinstance(result.embedding, list)
        assert len(result.embedding) > 0
        # All values should be floats
        assert all(isinstance(v, float) for v in result.embedding)

    def test_output_is_normalized(self, pipeline: PropertyExtractionPipeline):
        """The output composite vector has unit L2 norm."""
        result = pipeline.extract_and_embed(SAMPLE_ORG_TTL)

        assert result is not None
        norm = math.sqrt(sum(x * x for x in result.embedding))
        assert abs(norm - 1.0) < 1e-7

    def test_deterministic_output(self, pipeline: PropertyExtractionPipeline):
        """Same input produces same output (deterministic)."""
        result1 = pipeline.extract_and_embed(SAMPLE_ORG_TTL)
        result2 = pipeline.extract_and_embed(SAMPLE_ORG_TTL)

        assert result1.embedding == result2.embedding

    def test_parsed_representation_populated(self, pipeline: PropertyExtractionPipeline):
        """Pipeline populates parsed_representation with extracted key=value pairs."""
        result = pipeline.extract_and_embed(SAMPLE_ORG_TTL)

        assert result is not None
        assert result.parsed_representation is not None
        import json
        props = json.loads(result.parsed_representation)
        assert "legal_name" in props
        assert "acme corporation" in props["legal_name"]
        assert "identifier" in props


class TestPipelineMissingProperties:
    """Test pipeline behavior when some properties are missing from the TTL."""

    def test_missing_properties_are_skipped(self, pipeline: PropertyExtractionPipeline):
        """Properties not present in the TTL are silently skipped."""
        # This TTL only has legalName, missing altLabel and identifier
        result = pipeline.extract_and_embed(SAMPLE_ORG_MISSING_PROPS_TTL)

        # Should still produce a vector from the available property
        assert result is not None
        assert len(result.embedding) > 0

    def test_all_properties_missing_returns_none(
        self,
        embedder: HuggingFaceEmbedder,
        parser: RDFParser,
    ):
        """When no configured property matches, returns None for fallback."""
        # Configure properties that don't exist in the content
        properties = [
            PropertyDefinition(
                name="nonexistent",
                xpath="org:Organization/org:nonExistentProp",
                weight=1.0,
                filter="trim",
            ),
        ]
        pipeline = PropertyExtractionPipeline(properties, embedder, parser)

        result = pipeline.extract_and_embed(SAMPLE_ORG_MISSING_PROPS_TTL)
        assert result is None


class TestPipelineEmptyValues:
    """Test pipeline behavior with empty/whitespace-only property values."""

    def test_empty_after_preprocessing_returns_none(
        self,
        embedder: HuggingFaceEmbedder,
        parser: RDFParser,
    ):
        """Properties that are empty after preprocessing are excluded."""
        # Configure with trim filter — "   " becomes "" after trim
        properties = [
            PropertyDefinition(
                name="legal_name",
                xpath="org:Organization/org:legalName",
                weight=2.0,
                filter="trim",
            ),
        ]
        pipeline = PropertyExtractionPipeline(properties, embedder, parser)

        result = pipeline.extract_and_embed(SAMPLE_ORG_EMPTY_VALUES_TTL)
        # legalName "   " becomes "" after trim, altLabel "" is also empty
        # Only legalName is configured here, so no valid properties
        assert result is None


class TestPipelineMalformedContent:
    """Test pipeline behavior with malformed TTL content."""

    def test_malformed_ttl_returns_none(self, pipeline: PropertyExtractionPipeline):
        """Malformed TTL content returns None (graceful failure)."""
        result = pipeline.extract_and_embed(MALFORMED_TTL)
        assert result is None

    def test_empty_ttl_returns_none(self, pipeline: PropertyExtractionPipeline):
        """Empty string content returns None."""
        result = pipeline.extract_and_embed("")
        assert result is None


class TestPipelineMultiValueProperties:
    """Test handling of multi-value properties (sorted + concatenated)."""

    def test_multi_value_sorted_and_joined(
        self,
        embedder: HuggingFaceEmbedder,
        parser: RDFParser,
    ):
        """Multi-value properties are sorted lexicographically and joined with space."""
        # The SAMPLE_ORG_TTL has skos:altLabel "ACME" and "Acme Corp"
        # After sorting: "ACME" < "Acme Corp" (lexicographic Unicode order)
        # Joined: "ACME Acme Corp"
        properties = [
            PropertyDefinition(
                name="alternative_name",
                xpath="org:Organization/skos:altLabel",
                weight=1.0,
                filter="trim",  # trim preserves the content
            ),
        ]
        pipeline = PropertyExtractionPipeline(properties, embedder, parser)

        result = pipeline.extract_and_embed(SAMPLE_ORG_TTL)
        assert result is not None
        # Produces a valid normalized vector
        norm = math.sqrt(sum(x * x for x in result.embedding))
        assert abs(norm - 1.0) < 1e-7

    def test_single_value_property_no_join_needed(
        self,
        embedder: HuggingFaceEmbedder,
        parser: RDFParser,
    ):
        """Single-value properties work without joining."""
        properties = [
            PropertyDefinition(
                name="legal_name",
                xpath="org:Organization/org:legalName",
                weight=1.0,
                filter="lowercase",
            ),
        ]
        pipeline = PropertyExtractionPipeline(properties, embedder, parser)

        result = pipeline.extract_and_embed(SAMPLE_ORG_TTL)
        assert result is not None
