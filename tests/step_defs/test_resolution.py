"""
BDD Step Definitions — Resolution Feature
==========================================

Implements step definitions for tests/features/resolution.feature.
Tests the core entity resolution flow: new entities, cluster assignment,
and candidate ranking.
"""

import hashlib

import pytest
from pytest_bdd import given, parsers, scenario, then, when

from ere.models import EntityMention, EntityMentionIdentifier, EntityMentionResolutionRequest
from ere.storage import Cluster, StoredEntity


# ─── Scenarios ───────────────────────────────────────────────────────────────

pytestmark = pytest.mark.bdd


@scenario("../features/resolution.feature", "A new entity mention creates a singleton cluster")
def test_new_entity_singleton():
    pass


@scenario("../features/resolution.feature", "An equivalent entity mention joins an existing cluster")
def test_equivalent_entity_joins_cluster():
    pass


@scenario("../features/resolution.feature", "A non-equivalent entity mention creates a new cluster")
def test_non_equivalent_creates_new():
    pass


@scenario(
    "../features/resolution.feature",
    "Multiple candidates are returned ranked by confidence",
)
def test_multiple_candidates_ranked():
    pass


# ─── Given Steps ─────────────────────────────────────────────────────────────


@given("the ERE service is running with default configuration", target_fixture="ere_context")
def ere_service_running(ere_context):
    """Service is already initialized via the ere_context fixture."""
    return ere_context


@given(
    parsers.parse('no clusters exist for entity type "{entity_type}"'),
    target_fixture="ere_context",
)
def no_clusters_exist(ere_context, entity_type):
    """Ensure storage is empty for the given entity type."""
    clusters = ere_context.storage.get_all_clusters(entity_type=entity_type)
    assert len(clusters) == 0
    return ere_context


@given(
    parsers.parse('a cluster exists with representative content "{content}"'),
    target_fixture="ere_context",
)
def cluster_exists_with_content(ere_context, content):
    """Create a pre-existing cluster with the given representative content."""
    entity_type = "ORGANIZATION"
    cluster_id = f"existing-cluster-{hashlib.md5(content.encode()).hexdigest()[:8]}"

    entity = StoredEntity(
        source_id="test-source",
        request_id="pre-existing-001",
        entity_type=entity_type,
        content=content,
        content_type="text/plain",
        cluster_id=cluster_id,
    )

    cluster = Cluster(
        cluster_id=cluster_id,
        entity_type=entity_type,
        members=[entity],
        representative_content=content,
    )
    ere_context.storage.create_cluster(cluster)
    ere_context.storage.store_entity(entity)
    ere_context.existing_cluster_id = cluster_id
    return ere_context


@given(
    parsers.parse('multiple clusters exist for entity type "{entity_type}"'),
    target_fixture="ere_context",
)
def multiple_clusters_exist(ere_context, entity_type):
    """Create several clusters with varying content for ranking tests."""
    # Normalize entity_type to match what the service will use after normalization
    from ere.entity_types import EntityTypeRegistry
    registry = EntityTypeRegistry(ere_context.config.service.supported_entity_types)
    if registry.is_supported(entity_type):
        entity_type = registry.normalize(entity_type)
    contents = [
        "Alpha Corporation, London, UK, technology services",
        "Beta Industries, Paris, France, manufacturing",
        "Gamma Solutions, Berlin, Germany, consulting",
    ]
    for i, content in enumerate(contents):
        cluster_id = f"multi-cluster-{i}"
        entity = StoredEntity(
            source_id="test-source",
            request_id=f"pre-existing-{i}",
            entity_type=entity_type,
            content=content,
            content_type="text/plain",
            cluster_id=cluster_id,
        )
        cluster = Cluster(
            cluster_id=cluster_id,
            entity_type=entity_type,
            members=[entity],
            representative_content=content,
        )
        ere_context.storage.create_cluster(cluster)
        ere_context.storage.store_entity(entity)
    return ere_context


# ─── When Steps ──────────────────────────────────────────────────────────────


@when(
    parsers.parse(
        'ERS submits a resolution request for entity "{content}" with type "{entity_type}"'
    ),
    target_fixture="ere_context",
)
def submit_resolution_request(ere_context, content, entity_type):
    """Submit a resolution request and capture the response."""
    request = EntityMentionResolutionRequest(
        ere_request_id="test-req-001",
        entity_mention=EntityMention(
            identifiedBy=EntityMentionIdentifier(
                source_id="test-source",
                request_id="req-001",
                entity_type=entity_type,
            ),
            content_type="text/plain",
            content=content,
        ),
    )
    ere_context.service.process_request(request)
    ere_context.last_response = ere_context.broker.get_last_response()
    ere_context.last_request_id = "test-req-001"
    return ere_context


@when(
    parsers.parse(
        'ERS submits a resolution request for entity "{content}"'
    ),
    target_fixture="ere_context",
)
def submit_resolution_request_default_type(ere_context, content):
    """Submit a resolution request with default Organization type."""
    request = EntityMentionResolutionRequest(
        ere_request_id="test-req-002",
        entity_mention=EntityMention(
            identifiedBy=EntityMentionIdentifier(
                source_id="test-source",
                request_id="req-002",
                entity_type="http://www.w3.org/ns/org#Organization",
            ),
            content_type="text/plain",
            content=content,
        ),
    )
    ere_context.service.process_request(request)
    ere_context.last_response = ere_context.broker.get_last_response()
    ere_context.last_request_id = "test-req-002"
    return ere_context


@when(
    "ERS submits a resolution request for an entity similar to multiple clusters",
    target_fixture="ere_context",
)
def submit_similar_to_multiple(ere_context):
    """Submit an entity that partially matches multiple existing clusters."""
    # Content that shares tokens with multiple clusters
    content = "Alpha Solutions, London, technology consulting services"
    request = EntityMentionResolutionRequest(
        ere_request_id="test-req-multi",
        entity_mention=EntityMention(
            identifiedBy=EntityMentionIdentifier(
                source_id="test-source",
                request_id="req-multi",
                entity_type="http://www.w3.org/ns/org#Organization",
            ),
            content_type="text/plain",
            content=content,
        ),
    )
    ere_context.service.process_request(request)
    ere_context.last_response = ere_context.broker.get_last_response()
    return ere_context


# ─── Then Steps ──────────────────────────────────────────────────────────────


@then(parsers.parse("the ERE responds with exactly {count:d} candidate"))
@then(parsers.parse("the ERE responds with exactly {count:d} candidates"))
def response_has_exact_candidates(ere_context, count):
    """Verify the response contains exactly N candidates."""
    response = ere_context.last_response
    assert response is not None, "No response was published"
    assert response["type"] == "EntityMentionResolutionResponse"
    assert len(response["candidates"]) == count


@then(parsers.parse("the ERE responds with at least {count:d} candidate"))
@then(parsers.parse("the ERE responds with at least {count:d} candidates"))
def response_has_at_least_candidates(ere_context, count):
    """Verify the response contains at least N candidates."""
    response = ere_context.last_response
    assert response is not None
    assert len(response["candidates"]) >= count


@then(parsers.parse("the primary candidate has confidence score {score:f}"))
def primary_candidate_confidence(ere_context, score):
    """Verify the primary candidate's confidence score."""
    response = ere_context.last_response
    primary = response["candidates"][0]
    assert abs(primary["confidence_score"] - score) < 0.001


@then("the primary candidate cluster ID is deterministically derived from the entity triad")
def primary_candidate_deterministic(ere_context):
    """Verify the cluster ID is a SHA-256 hash of the entity triad."""
    response = ere_context.last_response
    primary = response["candidates"][0]
    # Compute expected canonical ID (entity_type is normalized to short name)
    composite = "test-sourcereq-001ORGANIZATION"
    expected_id = hashlib.sha256(composite.encode()).hexdigest()
    assert primary["cluster_id"] == expected_id


@then("the primary candidate references the existing cluster")
def primary_references_existing(ere_context):
    """Verify the primary candidate points to the pre-existing cluster."""
    response = ere_context.last_response
    primary = response["candidates"][0]
    assert primary["cluster_id"] == ere_context.existing_cluster_id


@then("the primary candidate is a newly created singleton cluster")
def primary_is_new_singleton(ere_context):
    """Verify the primary candidate is a new cluster (not the existing one)."""
    response = ere_context.last_response
    primary = response["candidates"][0]
    assert primary["cluster_id"] != ere_context.existing_cluster_id


@then("the primary candidate cluster ID differs from the existing cluster")
def primary_differs_from_existing(ere_context):
    """Verify the primary candidate is different from the pre-existing cluster."""
    response = ere_context.last_response
    primary = response["candidates"][0]
    assert primary["cluster_id"] != ere_context.existing_cluster_id


@then("the ERE responds with multiple candidates")
def response_has_multiple_candidates(ere_context):
    """Verify the response contains more than one candidate."""
    response = ere_context.last_response
    assert response is not None
    assert len(response["candidates"]) > 1


@then("candidates are ordered by confidence score descending")
def candidates_ordered_descending(ere_context):
    """Verify candidates are sorted by confidence (best first)."""
    response = ere_context.last_response
    scores = [c["confidence_score"] for c in response["candidates"]]
    assert scores == sorted(scores, reverse=True)


@then("the number of candidates does not exceed the configured maximum")
def candidates_within_max(ere_context):
    """Verify candidate count respects the max_candidates config."""
    response = ere_context.last_response
    max_candidates = ere_context.config.clustering.max_candidates
    assert len(response["candidates"]) <= max_candidates
