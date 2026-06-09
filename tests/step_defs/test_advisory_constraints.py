"""
BDD Step Definitions — Advisory Constraints Feature
===================================================

Implements step definitions for tests/features/advisory_constraints.feature.
Tests that proposed_cluster_ids and excluded_cluster_ids are handled correctly
as advisory (non-binding) hints.
"""

import pytest
from pytest_bdd import given, parsers, scenario, then, when

from ere.models import EntityMention, EntityMentionIdentifier, EntityMentionResolutionRequest
from ere.storage import Cluster, StoredEntity


# ─── Scenarios ───────────────────────────────────────────────────────────────

pytestmark = pytest.mark.bdd


@scenario(
    "../features/advisory_constraints.feature",
    "Proposed cluster ID is used for a new singleton cluster",
)
def test_proposed_cluster_used():
    pass


@scenario(
    "../features/advisory_constraints.feature",
    "Excluded cluster IDs are not returned as primary candidate",
)
def test_excluded_not_primary():
    pass


@scenario(
    "../features/advisory_constraints.feature",
    "ERE is not obligated to honor proposed clusters when a better match exists",
)
def test_ere_not_obligated():
    pass


# ─── Given Steps ─────────────────────────────────────────────────────────────


@given("the ERE service is running with default configuration", target_fixture="ere_context")
def ere_service_running(ere_context):
    return ere_context


@given(
    parsers.parse('no clusters exist for entity type "{entity_type}"'),
    target_fixture="ere_context",
)
def no_clusters_exist(ere_context, entity_type):
    clusters = ere_context.storage.get_all_clusters(entity_type=entity_type)
    assert len(clusters) == 0
    return ere_context


@given(
    parsers.parse('clusters "{cluster_a}" and "{cluster_b}" exist with similar content'),
    target_fixture="ere_context",
)
def two_clusters_exist(ere_context, cluster_a, cluster_b):
    """Create two clusters with similar content for exclusion testing."""
    entity_type = "http://www.w3.org/ns/org#Organization"
    base_content = "ACME Corporation, London, UK, technology services provider"

    for cluster_id, suffix in [(cluster_a, " alpha"), (cluster_b, " beta")]:
        content = base_content + suffix
        entity = StoredEntity(
            source_id="test-source",
            request_id=f"pre-{cluster_id}",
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


@given(
    parsers.parse(
        'a cluster "{cluster_id}" exists with highly similar content to the new entity'
    ),
    target_fixture="ere_context",
)
def cluster_with_similar_content(ere_context, cluster_id):
    """Create a cluster whose content is very similar to what will be submitted."""
    entity_type = "http://www.w3.org/ns/org#Organization"
    # This content will be very similar to the test entity submitted in the When step
    content = "ACME Corporation, London, United Kingdom, +44 1234567890, technology"

    entity = StoredEntity(
        source_id="test-source",
        request_id=f"pre-{cluster_id}",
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


# ─── When Steps ──────────────────────────────────────────────────────────────


@when(
    parsers.parse(
        'ERS submits a resolution request with a single proposed cluster ID "{proposed_id}"'
    ),
    target_fixture="ere_context",
)
def submit_with_proposed_id(ere_context, proposed_id):
    """Submit a request for a new entity with a proposed cluster ID."""
    request = EntityMentionResolutionRequest(
        ere_request_id="advisory-req-001",
        entity_mention=EntityMention(
            identifiedBy=EntityMentionIdentifier(
                source_id="test-source",
                request_id="adv-001",
                entity_type="http://www.w3.org/ns/org#Organization",
            ),
            content_type="text/plain",
            content="Brand New Entity That Has No Match",
        ),
        proposed_cluster_ids=[proposed_id],
    )
    ere_context.service.process_request(request)
    ere_context.last_response = ere_context.broker.get_last_response()
    return ere_context


@when(
    parsers.parse(
        'ERS submits a resolution request with excluded cluster IDs containing "{excluded_id}"'
    ),
    target_fixture="ere_context",
)
def submit_with_excluded_id(ere_context, excluded_id):
    """Submit a request with an excluded cluster ID."""
    request = EntityMentionResolutionRequest(
        ere_request_id="advisory-req-002",
        entity_mention=EntityMention(
            identifiedBy=EntityMentionIdentifier(
                source_id="test-source",
                request_id="adv-002",
                entity_type="http://www.w3.org/ns/org#Organization",
            ),
            content_type="text/plain",
            content="ACME Corporation, London, UK, technology services provider",
        ),
        excluded_cluster_ids=[excluded_id],
    )
    ere_context.service.process_request(request)
    ere_context.last_response = ere_context.broker.get_last_response()
    return ere_context


@when(
    parsers.parse('ERS submits a resolution request with proposed cluster ID "{proposed_id}"'),
    target_fixture="ere_context",
)
def submit_with_proposed_when_better_exists(ere_context, proposed_id):
    """Submit a request with a proposed ID when a better match already exists."""
    # Content very similar to the existing cluster
    request = EntityMentionResolutionRequest(
        ere_request_id="advisory-req-003",
        entity_mention=EntityMention(
            identifiedBy=EntityMentionIdentifier(
                source_id="test-source",
                request_id="adv-003",
                entity_type="http://www.w3.org/ns/org#Organization",
            ),
            content_type="text/plain",
            content="ACME Corporation, London, United Kingdom, +44 1234567890, technology",
        ),
        proposed_cluster_ids=[proposed_id],
    )
    ere_context.service.process_request(request)
    ere_context.last_response = ere_context.broker.get_last_response()
    return ere_context


# ─── Then Steps ──────────────────────────────────────────────────────────────


@then(parsers.parse('the primary candidate cluster ID is "{cluster_id}"'))
def primary_cluster_id_is(ere_context, cluster_id):
    """Verify the primary candidate has the expected cluster ID."""
    response = ere_context.last_response
    assert response is not None
    assert response["type"] == "EntityMentionResolutionResponse"
    primary = response["candidates"][0]
    assert primary["cluster_id"] == cluster_id


@then(parsers.parse("the primary candidate has confidence score {score:f}"))
def primary_confidence_score(ere_context, score):
    """Verify the primary candidate's confidence score."""
    response = ere_context.last_response
    primary = response["candidates"][0]
    assert abs(primary["confidence_score"] - score) < 0.001


@then(parsers.parse('the primary candidate cluster ID is not "{cluster_id}"'))
def primary_cluster_id_is_not(ere_context, cluster_id):
    """Verify the primary candidate does NOT have the given cluster ID."""
    response = ere_context.last_response
    assert response is not None
    assert response["type"] == "EntityMentionResolutionResponse"
    primary = response["candidates"][0]
    assert primary["cluster_id"] != cluster_id


@then(
    parsers.parse(
        'the primary candidate may be "{cluster_id}" rather than "{proposed_id}"'
    )
)
def primary_may_be_existing(ere_context, cluster_id, proposed_id):
    """
    Verify the ERE chose the better match over the proposed ID.
    The ERE is not obligated to honor proposals when a better match exists.
    """
    response = ere_context.last_response
    assert response is not None
    assert response["type"] == "EntityMentionResolutionResponse"
    primary = response["candidates"][0]
    # The ERE should prefer the existing cluster since content is nearly identical
    assert primary["cluster_id"] == cluster_id


@then("the ERE response is valid regardless of whether the proposal was honored")
def response_is_valid(ere_context):
    """Verify the response is structurally valid."""
    response = ere_context.last_response
    assert response is not None
    assert response["type"] == "EntityMentionResolutionResponse"
    assert len(response["candidates"]) >= 1
    for candidate in response["candidates"]:
        assert "cluster_id" in candidate
        assert 0.0 <= candidate["confidence_score"] <= 1.0
        assert 0.0 <= candidate["similarity_score"] <= 1.0
