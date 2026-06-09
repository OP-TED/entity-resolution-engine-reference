"""
Unit Tests — Resolution Engine
===============================

Tests the core clustering logic, similarity algorithms, and canonical ID generation.
"""

import hashlib

import pytest

from ere.config import ClusteringConfig
from ere.engine import (
    CosineSimilarity,
    JaccardSimilarity,
    LevenshteinSimilarity,
    ResolutionEngine,
    create_similarity_algorithm,
)
from ere.models import EntityMention, EntityMentionIdentifier
from ere.storage import Cluster, InMemoryStorage, StoredEntity


pytestmark = pytest.mark.unit


# ─── Similarity Algorithm Tests ──────────────────────────────────────────────


class TestCosineSimilarity:
    def test_identical_strings(self):
        algo = CosineSimilarity()
        assert algo.compute("hello world", "hello world") == pytest.approx(1.0)

    def test_identical_strings_never_exceed_one(self):
        algo = CosineSimilarity()

        score = algo.compute("Synthetic ACME Corp, London, UK", "Synthetic ACME Corp, London, UK")

        assert score == pytest.approx(1.0)
        assert 0.0 <= score <= 1.0

    def test_completely_different(self):
        algo = CosineSimilarity()
        score = algo.compute("aaa", "zzz")
        assert score < 0.1

    def test_empty_strings(self):
        algo = CosineSimilarity()
        assert algo.compute("", "") == 1.0

    def test_partial_overlap(self):
        algo = CosineSimilarity()
        score = algo.compute("hello world", "hello earth")
        assert 0.5 < score < 1.0


class TestJaccardSimilarity:
    def test_identical_tokens(self):
        algo = JaccardSimilarity()
        assert algo.compute("hello world", "hello world") == pytest.approx(1.0)

    def test_no_overlap(self):
        algo = JaccardSimilarity()
        assert algo.compute("hello world", "foo bar") == pytest.approx(0.0)

    def test_partial_overlap(self):
        algo = JaccardSimilarity()
        score = algo.compute("hello world foo", "hello world bar")
        # Intersection: {hello, world} = 2, Union: {hello, world, foo, bar} = 4
        assert score == pytest.approx(0.5)


class TestLevenshteinSimilarity:
    def test_identical_strings(self):
        algo = LevenshteinSimilarity()
        assert algo.compute("hello", "hello") == pytest.approx(1.0)

    def test_one_char_difference(self):
        algo = LevenshteinSimilarity()
        score = algo.compute("hello", "hallo")
        assert score == pytest.approx(0.8)  # 1 - 1/5

    def test_completely_different(self):
        algo = LevenshteinSimilarity()
        score = algo.compute("abc", "xyz")
        assert score == pytest.approx(0.0)


class TestAlgorithmFactory:
    def test_create_cosine(self):
        algo = create_similarity_algorithm("cosine")
        assert isinstance(algo, CosineSimilarity)

    def test_create_jaccard(self):
        algo = create_similarity_algorithm("jaccard")
        assert isinstance(algo, JaccardSimilarity)

    def test_create_levenshtein(self):
        algo = create_similarity_algorithm("levenshtein")
        assert isinstance(algo, LevenshteinSimilarity)

    def test_unknown_algorithm_raises(self):
        with pytest.raises(ValueError, match="Unknown similarity algorithm"):
            create_similarity_algorithm("unknown")


# ─── Resolution Engine Tests ─────────────────────────────────────────────────


class TestResolutionEngine:
    @pytest.fixture
    def engine_and_storage(self):
        storage = InMemoryStorage()
        config = ClusteringConfig(
            similarity_threshold=0.75,
            confidence_threshold=0.5,
            max_candidates=5,
            similarity_algorithm="jaccard",
        )
        engine = ResolutionEngine(config=config, storage=storage)
        return engine, storage

    def _make_mention(self, content: str, request_id: str = "req-001") -> EntityMention:
        return EntityMention(
            identifiedBy=EntityMentionIdentifier(
                source_id="test-source",
                request_id=request_id,
                entity_type="http://www.w3.org/ns/org#Organization",
            ),
            content_type="text/plain",
            content=content,
        )

    def test_new_entity_creates_singleton(self, engine_and_storage):
        """A new entity with no existing clusters creates a singleton."""
        engine, storage = engine_and_storage
        mention = self._make_mention("ACME Corporation London UK")

        result = engine.resolve(mention)

        assert len(result.candidates) == 1
        assert result.candidates[0].confidence_score == 1.0
        # Cluster was created in storage
        cluster = storage.get_cluster(result.candidates[0].cluster_id)
        assert cluster is not None
        assert len(cluster.members) == 1

    def test_canonical_id_is_deterministic(self, engine_and_storage):
        """The canonical ID is a SHA-256 hash of the entity triad."""
        engine, _ = engine_and_storage
        mention = self._make_mention("anything", request_id="det-001")

        result = engine.resolve(mention)

        expected = hashlib.sha256(
            "test-sourcedet-001http://www.w3.org/ns/org#Organization".encode()
        ).hexdigest()
        assert result.candidates[0].cluster_id == expected

    def test_similar_entity_joins_existing_cluster(self, engine_and_storage):
        """An entity similar to an existing cluster joins it."""
        engine, storage = engine_and_storage

        # Create an existing cluster
        existing_content = "ACME Corporation London United Kingdom technology"
        cluster = Cluster(
            cluster_id="existing-001",
            entity_type="http://www.w3.org/ns/org#Organization",
            members=[
                StoredEntity(
                    source_id="s",
                    request_id="r",
                    entity_type="http://www.w3.org/ns/org#Organization",
                    content=existing_content,
                    content_type="text/plain",
                )
            ],
            representative_content=existing_content,
        )
        storage.create_cluster(cluster)

        # Submit a very similar entity
        mention = self._make_mention(
            "ACME Corporation London United Kingdom technology services",
            request_id="new-001",
        )
        result = engine.resolve(mention)

        assert result.candidates[0].cluster_id == "existing-001"

    def test_excluded_clusters_are_skipped(self, engine_and_storage):
        """Excluded cluster IDs are not considered during resolution."""
        engine, storage = engine_and_storage

        # Create a cluster that would normally match
        content = "ACME Corporation London UK"
        cluster = Cluster(
            cluster_id="excluded-cluster",
            entity_type="http://www.w3.org/ns/org#Organization",
            members=[
                StoredEntity(
                    source_id="s",
                    request_id="r",
                    entity_type="http://www.w3.org/ns/org#Organization",
                    content=content,
                    content_type="text/plain",
                )
            ],
            representative_content=content,
        )
        storage.create_cluster(cluster)

        # Submit with the cluster excluded
        mention = self._make_mention(content, request_id="excl-001")
        result = engine.resolve(mention, excluded_cluster_ids=["excluded-cluster"])

        # Should create a new cluster instead
        assert result.candidates[0].cluster_id != "excluded-cluster"

    def test_proposed_cluster_id_used_for_singleton(self, engine_and_storage):
        """When no match exists and a single proposed ID is given, use it."""
        engine, _ = engine_and_storage
        mention = self._make_mention("Unique Entity No Match", request_id="prop-001")

        result = engine.resolve(mention, proposed_cluster_ids=["my-proposed-id"])

        assert result.candidates[0].cluster_id == "my-proposed-id"
