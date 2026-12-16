"""
BDD Step Definitions — Error Handling Feature
==============================================

Implements step definitions for tests/features/error_handling.feature.
Tests that the ERE correctly returns EREErrorResponse for invalid requests.
"""

import pytest
from pytest_bdd import given, parsers, scenario, then, when

from ere.models import EntityMention, EntityMentionIdentifier, EntityMentionResolutionRequest


# ─── Scenarios ───────────────────────────────────────────────────────────────

pytestmark = pytest.mark.bdd


@scenario("../features/error_handling.feature", "Unsupported entity type returns an error response")
def test_unsupported_entity_type():
    pass


@scenario("../features/error_handling.feature", "Empty entity content returns an error response")
def test_empty_content():
    pass


@scenario("../features/error_handling.feature", "Oversized entity content returns an error response")
def test_oversized_content():
    pass


@scenario(
    "../features/error_handling.feature",
    "Error response includes the original request ID for correlation",
)
def test_error_correlation():
    pass


# ─── Given Steps ─────────────────────────────────────────────────────────────


@given("the ERE service is running with default configuration", target_fixture="ere_context")
def ere_service_running(ere_context):
    return ere_context


# ─── When Steps ──────────────────────────────────────────────────────────────


@when(
    parsers.parse(
        'ERS submits a resolution request with unsupported entity type "{entity_type}"'
    ),
    target_fixture="ere_context",
)
def submit_unsupported_type(ere_context, entity_type):
    """Submit a request with an entity type not in the supported list."""
    request = EntityMentionResolutionRequest(
        ere_request_id="error-req-001",
        entity_mention=EntityMention(
            identifiedBy=EntityMentionIdentifier(
                source_id="test-source",
                request_id="err-001",
                entity_type=entity_type,
            ),
            content_type="text/plain",
            content="Some valid content",
        ),
    )
    ere_context.service.process_request(request)
    ere_context.last_response = ere_context.broker.get_last_response()
    return ere_context


@when("ERS submits a resolution request with empty content", target_fixture="ere_context")
def submit_empty_content(ere_context):
    """Submit a request with empty entity content."""
    request = EntityMentionResolutionRequest(
        ere_request_id="error-req-002",
        entity_mention=EntityMention(
            identifiedBy=EntityMentionIdentifier(
                source_id="test-source",
                request_id="err-002",
                entity_type="http://www.w3.org/ns/org#Organization",
            ),
            content_type="text/plain",
            content="   ",  # Whitespace-only counts as empty
        ),
    )
    ere_context.service.process_request(request)
    ere_context.last_response = ere_context.broker.get_last_response()
    return ere_context


@when(
    "ERS submits a resolution request with content exceeding the size limit",
    target_fixture="ere_context",
)
def submit_oversized_content(ere_context):
    """Submit a request with content larger than max_content_size (1024 bytes in test config)."""
    oversized_content = "X" * 2048  # Exceeds the 1024 byte test limit
    request = EntityMentionResolutionRequest(
        ere_request_id="error-req-003",
        entity_mention=EntityMention(
            identifiedBy=EntityMentionIdentifier(
                source_id="test-source",
                request_id="err-003",
                entity_type="http://www.w3.org/ns/org#Organization",
            ),
            content_type="text/plain",
            content=oversized_content,
        ),
    )
    ere_context.service.process_request(request)
    ere_context.last_response = ere_context.broker.get_last_response()
    return ere_context


@when(
    parsers.parse(
        'ERS submits any invalid resolution request with ere_request_id "{req_id}"'
    ),
    target_fixture="ere_context",
)
def submit_invalid_with_request_id(ere_context, req_id):
    """Submit an invalid request with a specific ere_request_id for correlation testing."""
    request = EntityMentionResolutionRequest(
        ere_request_id=req_id,
        entity_mention=EntityMention(
            identifiedBy=EntityMentionIdentifier(
                source_id="test-source",
                request_id="err-corr",
                entity_type="http://example.org/UnsupportedType",
            ),
            content_type="text/plain",
            content="Some content",
        ),
    )
    ere_context.service.process_request(request)
    ere_context.last_response = ere_context.broker.get_last_response()
    return ere_context


# ─── Then Steps ──────────────────────────────────────────────────────────────


@then("the ERE responds with an EREErrorResponse")
def response_is_error(ere_context):
    """Verify the response is an error response."""
    response = ere_context.last_response
    assert response is not None, "No response was published"
    assert response["type"] == "EREErrorResponse"


@then(parsers.parse('the error type is "{error_type}"'))
def error_type_matches(ere_context, error_type):
    """Verify the error_type field matches expected value."""
    response = ere_context.last_response
    assert response["error_type"] == error_type


@then("the error title indicates the entity type is not supported")
def error_title_unsupported_type(ere_context):
    """Verify error title mentions unsupported entity type."""
    response = ere_context.last_response
    assert "unsupported" in response["error_title"].lower() or "not supported" in response["error_title"].lower()


@then("the error title indicates the request is malformed")
def error_title_malformed(ere_context):
    """Verify error title mentions malformed request."""
    response = ere_context.last_response
    assert "malformed" in response["error_title"].lower()


@then("the error title indicates content exceeds the size limit")
def error_title_oversized(ere_context):
    """Verify error title mentions size limit."""
    response = ere_context.last_response
    assert "size" in response["error_title"].lower() or "exceeds" in response["error_title"].lower()


@then("no cluster references are included")
def no_clusters_in_error(ere_context):
    """Verify error response does not contain candidates."""
    response = ere_context.last_response
    assert "candidates" not in response or response.get("candidates") is None


@then(parsers.parse('the response ere_request_id is "{req_id}"'))
def response_request_id_matches(ere_context, req_id):
    """Verify the response carries the original request ID for correlation."""
    response = ere_context.last_response
    assert response["ere_request_id"] == req_id
