"""
Tests — Weighted Vector Combination
=====================================

Property-based tests verifying dimension preservation, normalization,
and unit tests for the single-embedding direction case.

**Validates: Requirements 6.1, 6.2, 6.3**
"""

import math

import numpy as np
import pytest
from hypothesis import given, settings, assume
from hypothesis import strategies as st

from ere.property_extraction import combine_weighted_embeddings


pytestmark = pytest.mark.unit


# ─── Strategies ──────────────────────────────────────────────────────────────

# Generate a non-zero embedding vector of a given dimension
def embedding_strategy(dim: int):
    """Generate a list of floats of a specific dimension."""
    return st.lists(
        st.floats(min_value=-10.0, max_value=10.0, allow_nan=False, allow_infinity=False),
        min_size=dim,
        max_size=dim,
    )


def positive_weight():
    """Generate a positive weight value."""
    return st.floats(min_value=0.01, max_value=10.0, allow_nan=False, allow_infinity=False)


# Generate a list of N embeddings (all same dimension D) with matching weights
@st.composite
def embeddings_and_weights(draw, min_count=1, max_count=5, min_dim=2, max_dim=50):
    """Generate a consistent set of embeddings and weights."""
    n = draw(st.integers(min_value=min_count, max_value=max_count))
    dim = draw(st.integers(min_value=min_dim, max_value=max_dim))
    embeddings = [draw(embedding_strategy(dim)) for _ in range(n)]
    weights = [draw(positive_weight()) for _ in range(n)]
    return embeddings, weights


# ─── Property-Based Tests ────────────────────────────────────────────────────


class TestDimensionPreservation:
    """Property: output dimension equals input embedding dimension.

    **Validates: Requirements 6.1, 6.2**
    """

    @given(data=embeddings_and_weights())
    @settings(max_examples=200)
    def test_output_dimension_equals_input_dimension(self, data):
        """For any set of D-dimensional embeddings, output has dimension D."""
        embeddings, weights = data
        result = combine_weighted_embeddings(embeddings, weights)
        expected_dim = len(embeddings[0])
        assert len(result) == expected_dim


class TestNormalization:
    """Property: L2 norm of non-zero output equals 1.0 within tolerance.

    **Validates: Requirements 6.3**
    """

    @given(data=embeddings_and_weights())
    @settings(max_examples=200)
    def test_nonzero_output_has_unit_norm(self, data):
        """For any non-zero weighted sum, the output has L2 norm == 1.0."""
        embeddings, weights = data
        result = combine_weighted_embeddings(embeddings, weights)

        norm = math.sqrt(sum(x * x for x in result))

        # If the norm is effectively zero (near-zero input), skip normalization check
        if norm < 1e-10:
            return

        # L2 norm should be 1.0 within floating-point tolerance
        assert abs(norm - 1.0) < 1e-7, f"Expected norm ~1.0, got {norm}"


# ─── Unit Tests ──────────────────────────────────────────────────────────────


class TestSingleEmbeddingDirection:
    """Unit test: single-embedding result direction matches input direction.

    **Validates: Requirements 6.4**
    """

    def test_single_embedding_preserves_direction(self):
        """A single embedding, when weighted and normalized, points in the same direction."""
        embedding = [3.0, 4.0, 0.0]  # norm = 5.0
        weight = [2.5]

        result = combine_weighted_embeddings([embedding], weight)

        # Normalized version of [3, 4, 0] is [0.6, 0.8, 0.0]
        expected = [3.0 / 5.0, 4.0 / 5.0, 0.0 / 5.0]
        for r, e in zip(result, expected):
            assert abs(r - e) < 1e-10

    def test_single_embedding_unit_weight(self):
        """Single embedding with weight 1.0 produces the normalized embedding."""
        embedding = [1.0, 1.0, 1.0]
        weight = [1.0]

        result = combine_weighted_embeddings([embedding], weight)

        norm = math.sqrt(3.0)
        expected = [1.0 / norm, 1.0 / norm, 1.0 / norm]
        for r, e in zip(result, expected):
            assert abs(r - e) < 1e-10

    def test_zero_embedding_returns_zero_vector(self):
        """A zero embedding produces a zero vector (edge case)."""
        embedding = [0.0, 0.0, 0.0]
        weight = [1.0]

        result = combine_weighted_embeddings([embedding], weight)
        assert result == [0.0, 0.0, 0.0]


class TestWeightedCombination:
    """Unit tests for multi-embedding combination behavior."""

    def test_two_identical_embeddings_same_direction(self):
        """Two identical embeddings produce the same direction regardless of weights."""
        embedding = [1.0, 2.0, 3.0]
        result = combine_weighted_embeddings([embedding, embedding], [1.0, 5.0])

        # Should still point in the [1, 2, 3] direction
        norm = math.sqrt(1 + 4 + 9)
        expected = [1.0 / norm, 2.0 / norm, 3.0 / norm]
        for r, e in zip(result, expected):
            assert abs(r - e) < 1e-10

    def test_orthogonal_embeddings_higher_weight_dominates(self):
        """With orthogonal vectors, the higher-weighted one contributes more."""
        e1 = [1.0, 0.0]
        e2 = [0.0, 1.0]

        # Give much higher weight to e1
        result = combine_weighted_embeddings([e1, e2], [10.0, 1.0])

        # The result should be closer to e1 direction (larger x than y component)
        assert result[0] > result[1]

    def test_empty_embeddings_raises(self):
        """Empty embeddings list raises ValueError."""
        with pytest.raises(ValueError, match="must not be empty"):
            combine_weighted_embeddings([], [])

    def test_mismatched_lengths_raises(self):
        """Mismatched lengths between embeddings and weights raises ValueError."""
        with pytest.raises(ValueError, match="Length mismatch"):
            combine_weighted_embeddings([[1.0, 2.0]], [1.0, 2.0])
