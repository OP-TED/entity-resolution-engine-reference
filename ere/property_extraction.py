"""
Property Extraction Module
===========================

Provides the weighted vector combination logic and the property extraction
pipeline orchestrating the full flow from RDF/TTL content to a Composite_Vector.

The core function `combine_weighted_embeddings` implements weighted summation
followed by L2 normalization to produce unit-length vectors suitable for
cosine similarity comparison.

The `PropertyExtractionPipeline` class orchestrates the full extraction flow:
    parse TTL → extract properties → preprocess → embed → combine weights

Usage:
    from ere.property_extraction import combine_weighted_embeddings, PropertyExtractionPipeline
    from ere.config import PropertyDefinition
    from ere.embedder import HuggingFaceEmbedder
    from ere.rdf_parser import RDFParser

    # Weighted combination
    embeddings = [[0.1, 0.2, 0.3], [0.4, 0.5, 0.6]]
    weights = [2.0, 1.0]
    composite = combine_weighted_embeddings(embeddings, weights)

    # Full pipeline
    pipeline = PropertyExtractionPipeline(properties, embedder, parser)
    vector = pipeline.extract_and_embed(ttl_content)
"""

import json
import logging
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import numpy as np

from ere.config import PropertyDefinition
from ere.preprocessing import PreprocessingFilter
from ere.rdf_parser import RDFParser, RDFParseError

if TYPE_CHECKING:
    from ere.embedder import HuggingFaceEmbedder

logger = logging.getLogger(__name__)


def combine_weighted_embeddings(
    embeddings: list[list[float]],
    weights: list[float],
) -> list[float]:
    """Multiply each embedding by its weight, sum, and normalize to unit length.

    Implements weighted vector combination for the Composite_Vector computation:
        1. Multiply each embedding vector by its corresponding scalar weight.
        2. Sum all weighted vectors element-wise.
        3. L2-normalize the resulting sum to unit length.

    Edge case: If the weighted sum is a zero vector (norm == 0), the zero
    vector is returned without division to avoid division-by-zero.

    Args:
        embeddings: List of embedding vectors, all of the same dimension D.
            Must contain at least one embedding.
        weights: Corresponding weights for each embedding. Must have the
            same length as embeddings. All weights must be positive.

    Returns:
        A normalized composite vector of dimension D as a list of floats.
        If the weighted sum is zero, returns a zero vector of dimension D.

    Raises:
        ValueError: If embeddings is empty, if weights length doesn't match
            embeddings length, or if any embedding has inconsistent dimensions.
    """
    if not embeddings:
        raise ValueError("embeddings must not be empty")
    if len(embeddings) != len(weights):
        raise ValueError(
            f"Length mismatch: {len(embeddings)} embeddings vs {len(weights)} weights"
        )

    # Validate all embeddings have the same dimension
    expected_dim = len(embeddings[0])
    for i, emb in enumerate(embeddings):
        if len(emb) != expected_dim:
            raise ValueError(
                f"Dimension mismatch at index {i}: expected {expected_dim}, got {len(emb)}. "
                f"This usually indicates a mix of model-generated and fallback embeddings."
            )

    vectors = np.array(embeddings, dtype=np.float64)
    weight_array = np.array(weights, dtype=np.float64).reshape(-1, 1)

    # Weighted summation
    weighted_sum = np.sum(vectors * weight_array, axis=0)

    # L2 normalization
    norm = np.linalg.norm(weighted_sum)
    if norm < 1e-15:
        return weighted_sum.tolist()

    return (weighted_sum / norm).tolist()


# ─── Maximum concatenated property value length ─────────────────────────────
_MAX_PROPERTY_VALUE_LENGTH = 10_000


@dataclass
class ExtractionResult:
    """Result of the property extraction pipeline.

    Attributes:
        embedding: The normalized Composite_Vector (list of floats).
        parsed_representation: JSON string of extracted key=value pairs
            for all properties that contributed to the embedding.
    """
    embedding: list[float]
    parsed_representation: str
    extracted_properties: dict[str, str] = field(default_factory=dict)


class PropertyExtractionPipeline:
    """Coordinates RDF parsing, property extraction, preprocessing, and embedding.

    Orchestrates the full flow from raw TTL content to a normalized
    Composite_Vector suitable for similarity comparison:

        1. Parse TTL content into an RDF graph
        2. For each configured property, extract values via XPath selector
        3. Sort multi-value results lexicographically, join with space
        4. Apply the configured preprocessing filter
        5. Embed non-empty preprocessed values
        6. Combine embeddings using configured weights (weighted sum + L2 norm)

    If no properties yield non-empty values after extraction and preprocessing,
    returns None to signal that the caller should fall back to full-content
    embedding.

    Args:
        properties: List of PropertyDefinition objects for a single entity type.
        embedder: HuggingFaceEmbedder instance for generating vectors.
        parser: RDFParser instance for parsing TTL content.
    """

    def __init__(
        self,
        properties: list[PropertyDefinition],
        embedder: "HuggingFaceEmbedder",
        parser: RDFParser,
    ):
        """Initialize the pipeline.

        Args:
            properties: List of property definitions to extract and embed.
            embedder: The embedding model to produce vectors from text.
            parser: The RDF/TTL parser for reading Turtle content.
        """
        self._properties = properties
        self._embedder = embedder
        self._parser = parser

    def extract_and_embed(self, ttl_content: str) -> ExtractionResult | None:
        """Execute the full extraction pipeline on TTL content.

        Parses the TTL content, extracts each configured property, applies
        preprocessing, then batch-embeds all non-empty values in a single model
        call and combines using weights.

        Args:
            ttl_content: Raw RDF/TTL (Turtle) string content.

        Returns:
            An ExtractionResult containing the Composite_Vector and a
            parsed_representation JSON string of extracted key=value pairs,
            or None if no properties produce non-empty values (signals
            fallback to full-content embedding).
        """
        # Step 1: Parse TTL content into RDF graph
        try:
            graph = self._parser.parse(ttl_content)
        except RDFParseError as e:
            logger.warning("pipeline-extract_and_embed PARSE_FAILED: %s", e)
            return None

        # Step 2-4: Extract and preprocess each property, collect texts to embed
        extracted_properties: dict[str, str] = {}
        texts_to_embed: list[str] = []
        embed_weights: list[float] = []
        embed_prop_names: list[str] = []

        for prop_def in self._properties:
            try:
                values = self._parser.extract_property(graph, prop_def.xpath)
            except (ValueError, Exception) as e:
                logger.debug(
                    "pipeline-extract_and_embed EXTRACT_FAILED prop=%s: %s",
                    prop_def.name, e,
                )
                continue

            if not values:
                logger.debug("pipeline-extract_and_embed EMPTY prop=%s", prop_def.name)
                continue

            sorted_values = sorted(values)
            concatenated = " ".join(sorted_values)

            if len(concatenated) > _MAX_PROPERTY_VALUE_LENGTH:
                concatenated = concatenated[:_MAX_PROPERTY_VALUE_LENGTH]

            preprocessed = concatenated
            for filter_name in prop_def.filters:
                before = preprocessed
                preprocessed = PreprocessingFilter.apply(preprocessed, filter_name)
                if PreprocessingFilter.did_transform(filter_name, before, preprocessed):
                    break

            if not preprocessed:
                logger.debug("pipeline-extract_and_embed EMPTY_AFTER_FILTER prop=%s filters=%s", prop_def.name, prop_def.filters)
                continue

            # Record the preprocessed value for parsed_representation
            extracted_properties[prop_def.name] = preprocessed

            # Skip embedding for properties with weight 0.0 — extract-only
            if prop_def.weight == 0.0:
                logger.info("pipeline-extract_and_embed prop=%s weight=0.00 (extract-only)", prop_def.name)
                continue

            # Queue for batch embedding
            texts_to_embed.append(preprocessed)
            embed_weights.append(prop_def.weight)
            embed_prop_names.append(prop_def.name)

        # Step 5: Batch-embed all properties in a single model call
        if not texts_to_embed:
            logger.info("pipeline-extract_and_embed NO_PROPERTIES → fallback")
            return None

        try:
            embeddings = self._embedder.embed_many(texts_to_embed)
        except Exception as e:
            logger.error("pipeline-extract_and_embed BATCH_EMBED_FAILED: %s", e)
            return None

        # Filter out any empty embeddings (shouldn't happen but defensive)
        valid_embeddings: list[list[float]] = []
        valid_weights: list[float] = []
        for i, emb in enumerate(embeddings):
            if emb:
                valid_embeddings.append(emb)
                valid_weights.append(embed_weights[i])
                logger.info("pipeline-extract_and_embed prop=%s weight=%.2f dim=%d", embed_prop_names[i], embed_weights[i], len(emb))

        if not valid_embeddings:
            logger.info("pipeline-extract_and_embed NO_VALID_EMBEDDINGS → fallback")
            return None

        # Step 6: Combine weighted embeddings
        composite = combine_weighted_embeddings(valid_embeddings, valid_weights)
        parsed_repr = json.dumps(extracted_properties, ensure_ascii=False)
        logger.info("pipeline-extract_and_embed COMBINED properties=%d dim=%d", len(valid_embeddings), len(composite))

        return ExtractionResult(
            embedding=composite,
            parsed_representation=parsed_repr,
            extracted_properties=extracted_properties,
        )
