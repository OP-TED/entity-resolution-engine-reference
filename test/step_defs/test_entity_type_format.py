"""
BDD Step Definitions — Entity Type Format Acceptance
=====================================================

Tests that both short name and full URI formats are accepted for entity_type.
"""

import pytest
from pytest_bdd import scenario, given, when, then, parsers

from ere.models import (
    EntityMention,
    EntityMentionIdentifier,
    EntityMentionResolutionRequest,
)


# ─── Scenarios ───────────────────────────────────────────────────────────────


@scenario("../features/entity_type_format.feature", "Resolution request with short name entity_type succeeds")
def test_short_name_accepted():
    pass


@scenario("../features/entity_type_format.feature", "Resolution request with full URI entity_type succeeds")
def test_full_uri_accepted():
    pass


@scenario("../features/entity_type_format.feature", "Both formats resolve to the same canonical form")
def test_both_formats_canonical():
    pass


# ─── Given Steps ─────────────────────────────────────────────────────────────


@given("the ERE service is running with default configuration")
def service_running(ere_context):
    """Service is already initialized via the ere_context fixture."""
    pass


# ─── When Steps ──────────────────────────────────────────────────────────────


@when(
    parsers.parse(
        'ERS submits a format test request for entity "{content}" with type "{entity_type}"'
    ),
    target_fixture="ere_context",
)
def submit_request_with_type(ere_context, content, entity_type):
    """Submit a resolution request with the specified entity type format."""
    request_id = f"fmt-{len(ere_context.broker.get_responses()) + 1:03d}"
    request = EntityMentionResolutionRequest(
        ere_request_id=f"fmt-req-{request_id}",
        entity_mention=EntityMention(
            identifiedBy=EntityMentionIdentifier(
                source_id="format-test",
                request_id=request_id,
                entity_type=entity_type,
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
def response_has_n_candidates(ere_context, count):
    """Verify exact candidate count."""
    response = ere_context.last_response
    assert response is not None
    assert response["type"] == "EntityMentionResolutionResponse"
    assert len(response["candidates"]) == count


@then(parsers.parse('the response entity_type is "{expected_type}"'))
def response_entity_type_is(ere_context, expected_type):
    """Verify the entity_type in the response."""
    response = ere_context.last_response
    assert response["entity_mention_id"]["entity_type"] == expected_type


@then(parsers.parse('both responses have entity_type "{expected_type}"'))
def both_responses_have_type(ere_context, expected_type):
    """Verify both responses have the same normalized entity_type."""
    responses = ere_context.broker.get_responses()
    assert len(responses) >= 2
    for resp in responses[-2:]:
        assert resp["entity_mention_id"]["entity_type"] == expected_type
