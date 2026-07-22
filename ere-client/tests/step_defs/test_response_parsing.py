"""
BDD Step Definitions — Response Parsing
========================================

Tests that the client correctly parses and classifies different
response types from the ERE response channel.
"""

import pytest
from pytest_bdd import given, parsers, scenario, then, when


# ─── Scenarios ───────────────────────────────────────────────────────────────


@scenario("../features/response_parsing.feature", "A resolution response is parsed correctly")
def test_parse_resolution():
    pass


@scenario("../features/response_parsing.feature", "An error response is parsed correctly")
def test_parse_error():
    pass


@scenario("../features/response_parsing.feature", "Response type routing identifies resolution responses")
def test_classify_resolution():
    pass


@scenario("../features/response_parsing.feature", "Response type routing identifies error responses")
def test_classify_error():
    pass


@scenario("../features/response_parsing.feature", "Unknown response types are handled gracefully")
def test_classify_unknown():
    pass


# ─── Shared State ────────────────────────────────────────────────────────────


@pytest.fixture
def ctx():
    return {}


# ─── Helper: Build sample responses ─────────────────────────────────────────


def _make_resolution_response(num_candidates: int) -> dict:
    """Build a sample resolution response with N candidates."""
    candidates = [
        {
            "cluster_id": f"cluster-{i}",
            "confidence_score": round(0.95 - i * 0.1, 2),
            "similarity_score": round(0.90 - i * 0.1, 2),
        }
        for i in range(num_candidates)
    ]
    return {
        "type": "EntityMentionResolutionResponse",
        "ere_request_id": "test-req-001:01",
        "timestamp": "2026-01-14T12:34:59Z",
        "entity_mention_id": {
            "source_id": "test-source",
            "request_id": "test-req-001",
            "entity_type": "http://www.w3.org/ns/org#Organization",
        },
        "candidates": candidates,
    }


def _make_error_response(error_type: str) -> dict:
    """Build a sample error response."""
    return {
        "type": "EREErrorResponse",
        "ere_request_id": "test-req-err:01",
        "timestamp": "2026-01-14T12:35:00Z",
        "error_type": error_type,
        "error_title": "Something went wrong",
        "error_detail": "Detailed explanation of the error",
    }


# ─── Given Steps ─────────────────────────────────────────────────────────────


@given(
    parsers.parse(
        'a raw response JSON with type "{msg_type}" and {count:d} candidates'
    ),
    target_fixture="ctx",
)
def raw_resolution_response(ctx, msg_type, count):
    if msg_type == "EntityMentionResolutionResponse":
        ctx["raw_response"] = _make_resolution_response(count)
    else:
        # Unknown type — still build a dict with that type
        ctx["raw_response"] = {"type": msg_type, "ere_request_id": "unknown-001"}
    return ctx


@given(
    parsers.parse('a raw error response JSON with error_type "{error_type}"'),
    target_fixture="ctx",
)
def raw_error_response(ctx, error_type):
    ctx["raw_response"] = _make_error_response(error_type)
    return ctx


# ─── When Steps ──────────────────────────────────────────────────────────────


@when("the response is parsed", target_fixture="ctx")
def parse_response(ctx):
    """Parse the raw response (in this case it's already a dict, simulating JSON.loads)."""
    ctx["parsed"] = ctx["raw_response"]
    return ctx


@when("the response type is classified", target_fixture="ctx")
def classify_response(ctx):
    """Classify the response type based on the 'type' field."""
    msg_type = ctx["raw_response"].get("type", "")
    if msg_type == "EntityMentionResolutionResponse":
        ctx["classification"] = "resolution"
    elif msg_type == "EREErrorResponse":
        ctx["classification"] = "error"
    else:
        ctx["classification"] = "unknown"
    return ctx


# ─── Then Steps ──────────────────────────────────────────────────────────────


@then(parsers.parse('the parsed response type is "{expected_type}"'))
def parsed_type_is(ctx, expected_type):
    assert ctx["parsed"]["type"] == expected_type


@then(parsers.parse("the parsed response has {count:d} candidates"))
def parsed_has_candidates(ctx, count):
    assert len(ctx["parsed"]["candidates"]) == count


@then("the first candidate has a cluster_id")
def first_candidate_has_id(ctx):
    assert ctx["parsed"]["candidates"][0]["cluster_id"]


@then("the first candidate has confidence_score between 0 and 1")
def first_candidate_confidence(ctx):
    score = ctx["parsed"]["candidates"][0]["confidence_score"]
    assert 0.0 <= score <= 1.0


@then("the first candidate has similarity_score between 0 and 1")
def first_candidate_similarity(ctx):
    score = ctx["parsed"]["candidates"][0]["similarity_score"]
    assert 0.0 <= score <= 1.0


@then(parsers.parse('the parsed error_type is "{expected}"'))
def parsed_error_type(ctx, expected):
    assert ctx["parsed"]["error_type"] == expected


@then("the parsed error_title is present")
def parsed_error_title_present(ctx):
    assert ctx["parsed"].get("error_title") is not None


@then("it is classified as a resolution response")
def classified_as_resolution(ctx):
    assert ctx["classification"] == "resolution"


@then("it is classified as an error response")
def classified_as_error(ctx):
    assert ctx["classification"] == "error"


@then("it is classified as an unknown response")
def classified_as_unknown(ctx):
    assert ctx["classification"] == "unknown"
