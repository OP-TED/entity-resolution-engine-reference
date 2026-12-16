"""
BDD Step Definitions — Request Building
========================================

Tests that the client constructs well-formed resolution requests
conforming to the ERS–ERE contract schema.
"""

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path

import pytest
from pytest_bdd import given, parsers, scenario, then, when

from ere_client.config import load_config


# ─── Scenarios ───────────────────────────────────────────────────────────────


@scenario("../features/request_building.feature", "A basic request is constructed with required fields")
def test_basic_request():
    pass


@scenario("../features/request_building.feature", "Custom source_id and entity_type override defaults")
def test_custom_overrides():
    pass


@scenario("../features/request_building.feature", "Proposed cluster IDs are included when specified")
def test_proposed_ids():
    pass


@scenario("../features/request_building.feature", "Excluded cluster IDs are included when specified")
def test_excluded_ids():
    pass


@scenario("../features/request_building.feature", "Request from JSON file is loaded correctly")
def test_load_from_file():
    pass


# ─── Shared State ────────────────────────────────────────────────────────────


@pytest.fixture
def ctx():
    return {}


# ─── Helper: Build request (mirrors cli.py logic) ───────────────────────────


def _build_request(
    content: str,
    source_id: str = "ere-client",
    entity_type: str = "http://www.w3.org/ns/org#Organization",
    content_type: str = "text/turtle",
    proposed: list[str] | None = None,
    excluded: list[str] | None = None,
) -> dict:
    """Build a request dict the same way the CLI does."""
    req_id = str(uuid.uuid4())[:12]
    request_data = {
        "type": "EntityMentionResolutionRequest",
        "ere_request_id": f"{req_id}:01",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "entity_mention": {
            "identifiedBy": {
                "source_id": source_id,
                "request_id": req_id,
                "entity_type": entity_type,
            },
            "content_type": content_type,
            "content": content,
        },
    }
    if proposed:
        request_data["proposed_cluster_ids"] = proposed
    if excluded:
        request_data["excluded_cluster_ids"] = excluded
    return request_data


# ─── Given Steps ─────────────────────────────────────────────────────────────


@given(parsers.parse('entity content "{content}"'), target_fixture="ctx")
def entity_content(ctx, content):
    ctx["content"] = content
    return ctx


@given("a JSON file containing a valid EntityMentionResolutionRequest", target_fixture="ctx")
def json_file_with_request(tmp_path, ctx):
    """Create a temporary JSON file with a sample request."""
    request = {
        "type": "EntityMentionResolutionRequest",
        "ere_request_id": "sample-001:01",
        "timestamp": "2026-01-14T12:34:56Z",
        "entity_mention": {
            "identifiedBy": {
                "source_id": "TEDSWS",
                "request_id": "sample-001",
                "entity_type": "http://www.w3.org/ns/org#Organization",
            },
            "content_type": "text/turtle",
            "content": "epd:ent005 a org:Organization .",
        },
    }
    filepath = tmp_path / "test_request.json"
    filepath.write_text(json.dumps(request))
    ctx["filepath"] = str(filepath)
    return ctx


# ─── When Steps ──────────────────────────────────────────────────────────────


@when("a resolution request is built with default configuration", target_fixture="ctx")
def build_with_defaults(ctx):
    ctx["request"] = _build_request(ctx["content"])
    return ctx


@when(
    parsers.parse(
        'a resolution request is built with source_id "{source_id}" and entity_type "{entity_type}"'
    ),
    target_fixture="ctx",
)
def build_with_overrides(ctx, source_id, entity_type):
    ctx["request"] = _build_request(ctx["content"], source_id=source_id, entity_type=entity_type)
    return ctx


@when(
    parsers.parse(
        'a resolution request is built with proposed cluster IDs "{id1}" and "{id2}"'
    ),
    target_fixture="ctx",
)
def build_with_proposed(ctx, id1, id2):
    ctx["request"] = _build_request(ctx["content"], proposed=[id1, id2])
    return ctx


@when(
    parsers.parse('a resolution request is built with excluded cluster IDs "{id1}"'),
    target_fixture="ctx",
)
def build_with_excluded(ctx, id1):
    ctx["request"] = _build_request(ctx["content"], excluded=[id1])
    return ctx


@when("the request is loaded from the file", target_fixture="ctx")
def load_request_from_file(ctx):
    with open(ctx["filepath"]) as f:
        ctx["request"] = json.load(f)
    return ctx


# ─── Then Steps ──────────────────────────────────────────────────────────────


@then(parsers.parse('the request type is "{expected_type}"'))
def request_type_is(ctx, expected_type):
    assert ctx["request"]["type"] == expected_type


@then("the request has a non-empty ere_request_id")
def request_has_id(ctx):
    assert ctx["request"]["ere_request_id"]
    assert len(ctx["request"]["ere_request_id"]) > 0


@then("the request has a timestamp")
def request_has_timestamp(ctx):
    assert ctx["request"]["timestamp"] is not None


@then("the entity mention contains the provided content")
def mention_has_content(ctx):
    assert ctx["request"]["entity_mention"]["content"] == ctx["content"]


@then(parsers.parse('the entity mention has source_id "{source_id}"'))
def mention_source_id(ctx, source_id):
    assert ctx["request"]["entity_mention"]["identifiedBy"]["source_id"] == source_id


@then(parsers.parse('the entity mention has entity_type "{entity_type}"'))
def mention_entity_type(ctx, entity_type):
    assert ctx["request"]["entity_mention"]["identifiedBy"]["entity_type"] == entity_type


@then(parsers.parse('the entity mention has content_type "{content_type}"'))
def mention_content_type(ctx, content_type):
    assert ctx["request"]["entity_mention"]["content_type"] == content_type


@then(parsers.parse("the request contains proposed_cluster_ids with {count:d} entries"))
def request_has_proposed_count(ctx, count):
    assert len(ctx["request"]["proposed_cluster_ids"]) == count


@then(parsers.parse('proposed_cluster_ids includes "{cluster_id}"'))
def proposed_includes(ctx, cluster_id):
    assert cluster_id in ctx["request"]["proposed_cluster_ids"]


@then(parsers.parse("the request contains excluded_cluster_ids with {count:d} entry"))
@then(parsers.parse("the request contains excluded_cluster_ids with {count:d} entries"))
def request_has_excluded_count(ctx, count):
    assert len(ctx["request"]["excluded_cluster_ids"]) == count


@then(parsers.parse('excluded_cluster_ids includes "{cluster_id}"'))
def excluded_includes(ctx, cluster_id):
    assert cluster_id in ctx["request"]["excluded_cluster_ids"]


@then(parsers.parse('the loaded request type is "{expected_type}"'))
def loaded_request_type(ctx, expected_type):
    assert ctx["request"]["type"] == expected_type


@then(parsers.parse('the loaded request has ere_request_id "{expected_id}"'))
def loaded_request_id(ctx, expected_id):
    assert ctx["request"]["ere_request_id"] == expected_id
