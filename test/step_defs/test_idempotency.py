"""
BDD Step Definitions — Idempotency Feature
===========================================

Implements step definitions for tests/features/idempotency.feature.
Tests that repeated identical requests produce stable, identical results.
"""

import pytest
from pytest_bdd import given, parsers, scenario, then, when

from ere.models import EntityMention, EntityMentionIdentifier, EntityMentionResolutionRequest


# ─── Scenarios ───────────────────────────────────────────────────────────────

pytestmark = pytest.mark.bdd


@scenario("../features/idempotency.feature", "Repeated resolution request returns identical candidates")
def test_repeated_request_identical():
    pass


@scenario(
    "../features/idempotency.feature",
    "Repeated resolution request with proposed clusters returns identical candidates",
)
def test_repeated_with_proposed():
    pass


@scenario(
    "../features/idempotency.feature",
    "Repeated resolution request with excluded clusters returns identical candidates",
)
def test_repeated_with_excluded():
    pass


# ─── Given Steps ─────────────────────────────────────────────────────────────


@given("the ERE service is running with default configuration", target_fixture="ere_context")
def ere_service_running(ere_context):
    return ere_context


@given(
    parsers.parse('a resolution request for entity "{content}" has been processed'),
    target_fixture="ere_context",
)
def request_already_processed(ere_context, content):
    """Process an initial request and store the response for comparison."""
    request = EntityMentionResolutionRequest(
        ere_request_id="idempotent-req-001",
        entity_mention=EntityMention(
            identifiedBy=EntityMentionIdentifier(
                source_id="test-source",
                request_id="idem-001",
                entity_type="http://www.w3.org/ns/org#Organization",
            ),
            content_type="text/plain",
            content=content,
        ),
    )
    ere_context.service.process_request(request)
    ere_context.first_response = ere_context.broker.get_last_response()
    ere_context._idempotent_content = content
    return ere_context


@given(
    parsers.parse(
        'a resolution request for entity "{content}" with proposed cluster IDs has been processed'
    ),
    target_fixture="ere_context",
)
def request_with_proposed_processed(ere_context, content):
    """Process an initial request with proposed clusters."""
    request = EntityMentionResolutionRequest(
        ere_request_id="idempotent-proposed-001",
        entity_mention=EntityMention(
            identifiedBy=EntityMentionIdentifier(
                source_id="test-source",
                request_id="idem-proposed-001",
                entity_type="http://www.w3.org/ns/org#Organization",
            ),
            content_type="text/plain",
            content=content,
        ),
        proposed_cluster_ids=["proposed-cluster-abc"],
    )
    ere_context.service.process_request(request)
    ere_context.first_response = ere_context.broker.get_last_response()
    ere_context._idempotent_content = content
    ere_context._proposed_ids = ["proposed-cluster-abc"]
    return ere_context


@given(
    parsers.parse(
        'a resolution request for entity "{content}" with excluded cluster IDs has been processed'
    ),
    target_fixture="ere_context",
)
def request_with_excluded_processed(ere_context, content):
    """Process an initial request with excluded clusters."""
    request = EntityMentionResolutionRequest(
        ere_request_id="idempotent-excluded-001",
        entity_mention=EntityMention(
            identifiedBy=EntityMentionIdentifier(
                source_id="test-source",
                request_id="idem-excluded-001",
                entity_type="http://www.w3.org/ns/org#Organization",
            ),
            content_type="text/plain",
            content=content,
        ),
        excluded_cluster_ids=["excluded-cluster-xyz"],
    )
    ere_context.service.process_request(request)
    ere_context.first_response = ere_context.broker.get_last_response()
    ere_context._idempotent_content = content
    ere_context._excluded_ids = ["excluded-cluster-xyz"]
    return ere_context


# ─── When Steps ──────────────────────────────────────────────────────────────


@when("the same resolution request is submitted again", target_fixture="ere_context")
def submit_same_request_again(ere_context):
    """Re-submit the identical request."""
    request = EntityMentionResolutionRequest(
        ere_request_id="idempotent-req-001",
        entity_mention=EntityMention(
            identifiedBy=EntityMentionIdentifier(
                source_id="test-source",
                request_id="idem-001",
                entity_type="http://www.w3.org/ns/org#Organization",
            ),
            content_type="text/plain",
            content=ere_context._idempotent_content,
        ),
    )
    ere_context.service.process_request(request)
    ere_context.last_response = ere_context.broker.get_last_response()
    return ere_context


@when(
    "the same resolution request with proposed cluster IDs is submitted again",
    target_fixture="ere_context",
)
def submit_same_with_proposed_again(ere_context):
    """Re-submit the identical request with proposed clusters."""
    request = EntityMentionResolutionRequest(
        ere_request_id="idempotent-proposed-001",
        entity_mention=EntityMention(
            identifiedBy=EntityMentionIdentifier(
                source_id="test-source",
                request_id="idem-proposed-001",
                entity_type="http://www.w3.org/ns/org#Organization",
            ),
            content_type="text/plain",
            content=ere_context._idempotent_content,
        ),
        proposed_cluster_ids=ere_context._proposed_ids,
    )
    ere_context.service.process_request(request)
    ere_context.last_response = ere_context.broker.get_last_response()
    return ere_context


@when(
    "the same resolution request with excluded cluster IDs is submitted again",
    target_fixture="ere_context",
)
def submit_same_with_excluded_again(ere_context):
    """Re-submit the identical request with excluded clusters."""
    request = EntityMentionResolutionRequest(
        ere_request_id="idempotent-excluded-001",
        entity_mention=EntityMention(
            identifiedBy=EntityMentionIdentifier(
                source_id="test-source",
                request_id="idem-excluded-001",
                entity_type="http://www.w3.org/ns/org#Organization",
            ),
            content_type="text/plain",
            content=ere_context._idempotent_content,
        ),
        excluded_cluster_ids=ere_context._excluded_ids,
    )
    ere_context.service.process_request(request)
    ere_context.last_response = ere_context.broker.get_last_response()
    return ere_context


# ─── Then Steps ──────────────────────────────────────────────────────────────


@then("the response contains the same candidates as the first response")
def same_candidates_as_first(ere_context):
    """Verify candidates match the first response exactly."""
    first = ere_context.first_response
    second = ere_context.last_response

    assert first is not None
    assert second is not None

    first_candidates = first["candidates"]
    second_candidates = second["candidates"]

    assert len(first_candidates) == len(second_candidates)
    for c1, c2 in zip(first_candidates, second_candidates):
        assert c1["cluster_id"] == c2["cluster_id"]
        assert abs(c1["confidence_score"] - c2["confidence_score"]) < 0.001


@then("the candidate ordering is identical")
def candidate_ordering_identical(ere_context):
    """Verify candidate order is stable across repeated requests."""
    first_ids = [c["cluster_id"] for c in ere_context.first_response["candidates"]]
    second_ids = [c["cluster_id"] for c in ere_context.last_response["candidates"]]
    assert first_ids == second_ids
