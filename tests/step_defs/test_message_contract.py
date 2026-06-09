"""
BDD Step Definitions — Message Contract Feature
================================================

Implements step definitions for tests/features/message_contract.feature.
Tests that all messages conform to the ERS–ERE contract schema structure.
"""

from datetime import datetime

import pytest
from pytest_bdd import given, scenario, then, when

from ere.models import EntityMention, EntityMentionIdentifier, EntityMentionResolutionRequest


# ─── Scenarios ───────────────────────────────────────────────────────────────

pytestmark = pytest.mark.bdd


@scenario("../features/message_contract.feature", "Resolution response contains all required fields")
def test_response_required_fields():
    pass


@scenario("../features/message_contract.feature", "Each candidate contains required scoring fields")
def test_candidate_scoring_fields():
    pass


@scenario("../features/message_contract.feature", "Error response contains all required fields")
def test_error_required_fields():
    pass


@scenario(
    "../features/message_contract.feature",
    "Type discriminator enables polymorphic deserialization",
)
def test_type_discriminator():
    pass


# ─── Given Steps ─────────────────────────────────────────────────────────────


@given("the ERE service is running with default configuration", target_fixture="ere_context")
def ere_service_running(ere_context):
    return ere_context


# ─── When Steps ──────────────────────────────────────────────────────────────


@when("ERS submits a valid resolution request", target_fixture="ere_context")
def submit_valid_request(ere_context):
    """Submit a well-formed resolution request."""
    request = EntityMentionResolutionRequest(
        ere_request_id="contract-req-001",
        entity_mention=EntityMention(
            identifiedBy=EntityMentionIdentifier(
                source_id="contract-source",
                request_id="contract-001",
                entity_type="http://www.w3.org/ns/org#Organization",
            ),
            content_type="text/turtle",
            content='epd:ent001 a org:Organization; org:legalName "Test Corp" .',
        ),
    )
    ere_context.service.process_request(request)
    ere_context.last_response = ere_context.broker.get_last_response()
    ere_context.last_request_id = "contract-req-001"
    ere_context.last_entity_triad = {
        "source_id": "contract-source",
        "request_id": "contract-001",
        "entity_type": "http://www.w3.org/ns/org#Organization",
    }
    return ere_context


@when("ERS submits a request with unsupported entity type", target_fixture="ere_context")
def submit_unsupported_type(ere_context):
    """Submit a request with an unsupported entity type to trigger error response."""
    request = EntityMentionResolutionRequest(
        ere_request_id="contract-err-001",
        entity_mention=EntityMention(
            identifiedBy=EntityMentionIdentifier(
                source_id="contract-source",
                request_id="contract-err-001",
                entity_type="http://example.org/UnsupportedType",
            ),
            content_type="text/plain",
            content="Some content",
        ),
    )
    ere_context.service.process_request(request)
    ere_context.last_response = ere_context.broker.get_last_response()
    ere_context.last_request_id = "contract-err-001"
    return ere_context


# ─── Then Steps ──────────────────────────────────────────────────────────────


@then('the response contains field "type" with value "EntityMentionResolutionResponse"')
def response_type_field(ere_context):
    response = ere_context.last_response
    assert response["type"] == "EntityMentionResolutionResponse"


@then('the response contains field "ere_request_id" matching the request')
def response_request_id_matches(ere_context):
    response = ere_context.last_response
    assert response["ere_request_id"] == ere_context.last_request_id


@then('the response contains field "entity_mention_id" with the request\'s entity triad')
def response_entity_mention_id(ere_context):
    response = ere_context.last_response
    emi = response["entity_mention_id"]
    expected = ere_context.last_entity_triad
    assert emi["source_id"] == expected["source_id"]
    assert emi["request_id"] == expected["request_id"]
    assert emi["entity_type"] == expected["entity_type"]


@then('the response contains a non-empty "candidates" list')
def response_has_candidates(ere_context):
    response = ere_context.last_response
    assert "candidates" in response
    assert len(response["candidates"]) > 0


@then('the response contains field "timestamp" in ISO-8601 format')
def response_has_timestamp(ere_context):
    response = ere_context.last_response
    assert "timestamp" in response
    # Verify it's parseable as ISO-8601
    ts = response["timestamp"]
    assert ts is not None
    # Pydantic serializes datetime as ISO string
    datetime.fromisoformat(ts)


@then('each candidate in the response contains "cluster_id"')
def each_candidate_has_cluster_id(ere_context):
    response = ere_context.last_response
    for candidate in response["candidates"]:
        assert "cluster_id" in candidate
        assert candidate["cluster_id"]  # Non-empty


@then('each candidate contains "confidence_score" between 0.0 and 1.0')
def each_candidate_has_confidence(ere_context):
    response = ere_context.last_response
    for candidate in response["candidates"]:
        assert "confidence_score" in candidate
        assert 0.0 <= candidate["confidence_score"] <= 1.0


@then('each candidate contains "similarity_score" between 0.0 and 1.0')
def each_candidate_has_similarity(ere_context):
    response = ere_context.last_response
    for candidate in response["candidates"]:
        assert "similarity_score" in candidate
        assert 0.0 <= candidate["similarity_score"] <= 1.0


@then('the error response contains field "type" with value "EREErrorResponse"')
def error_type_field(ere_context):
    response = ere_context.last_response
    assert response["type"] == "EREErrorResponse"


@then('the error response contains field "ere_request_id" matching the request')
def error_request_id_matches(ere_context):
    response = ere_context.last_response
    assert response["ere_request_id"] == ere_context.last_request_id


@then('the error response contains field "error_type"')
def error_has_error_type(ere_context):
    response = ere_context.last_response
    assert "error_type" in response
    assert response["error_type"]  # Non-empty


@then('the error response contains field "timestamp" in ISO-8601 format')
def error_has_timestamp(ere_context):
    response = ere_context.last_response
    assert "timestamp" in response
    ts = response["timestamp"]
    assert ts is not None
    datetime.fromisoformat(ts)


@then('the response "type" field value matches the concrete message class name')
def type_matches_class_name(ere_context):
    response = ere_context.last_response
    # The type field should be the exact class name for polymorphic deserialization
    assert response["type"] in [
        "EntityMentionResolutionResponse",
        "EREErrorResponse",
    ]
