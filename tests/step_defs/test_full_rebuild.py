"""
BDD Step Definitions — Full Rebuild
=====================================

Tests the FullRebuildRequest → FullRebuildResponse contract flow.
"""

import pytest
from pytest_bdd import scenario, given, when, then, parsers

from ere.main import _dispatch_message
from ere.models import FullRebuildRequest
from ere.storage import Cluster, ClusterMember, StoredEntity


# ─── Scenarios ───────────────────────────────────────────────────────────────


@scenario("../features/full_rebuild.feature", "Full rebuild clears all data and responds with acknowledgment")
def test_full_rebuild_clears_data():
    pass


@scenario("../features/full_rebuild.feature", "Full rebuild on empty storage still acknowledges")
def test_full_rebuild_empty_storage():
    pass


@scenario("../features/full_rebuild.feature", "Consumer loop dispatches FullRebuildRequest correctly")
def test_dispatch_rebuild():
    pass


# ─── Given Steps ─────────────────────────────────────────────────────────────


@given("the ERE service is running with default configuration")
def service_running(ere_context):
    """Service is already initialized via the ere_context fixture."""
    pass


@given("clusters and entities exist in storage")
def clusters_and_entities_exist(ere_context):
    """Populate storage with sample data."""
    entity_type = "http://www.w3.org/ns/org#Organization"
    entity = StoredEntity(
        source_id="test-src",
        request_id="test-req-001",
        entity_type=entity_type,
        content="ACME Corp data",
        content_type="text/plain",
        cluster_id="cluster-001",
    )
    ere_context.storage.store_entity(entity)

    cluster = Cluster(
        cluster_id="cluster-001",
        entity_type=entity_type,
        members=[
            ClusterMember(
                source_id="test-src",
                request_id="test-req-001",
                entity_type=entity_type,
            )
        ],
        representative_content="ACME Corp data",
    )
    ere_context.storage.create_cluster(cluster)


@given(parsers.parse('no clusters exist for entity type "{entity_type}"'))
def no_clusters_exist(ere_context, entity_type):
    """Storage is already empty by default from ere_context fixture."""
    pass


# ─── When Steps ──────────────────────────────────────────────────────────────


@when(parsers.parse('ERS submits a FullRebuildRequest with ere_request_id "{request_id}"'))
def submit_rebuild_request(ere_context, request_id):
    """Submit a rebuild request directly to the service."""
    rebuild = FullRebuildRequest(ere_request_id=request_id)
    ere_context.service.process_rebuild(rebuild)
    ere_context.last_request_id = request_id


@when("a FullRebuildRequest message is enqueued and dispatched")
def enqueue_and_dispatch_rebuild(ere_context):
    """Simulate the consumer loop: enqueue, consume, dispatch."""
    ere_context.broker.enqueue_request({
        "type": "FullRebuildRequest",
        "ere_request_id": "dispatch-rebuild-001",
    })
    message = ere_context.broker.consume_request()
    assert message is not None
    _dispatch_message(ere_context.service, message)
    ere_context.last_request_id = "dispatch-rebuild-001"


# ─── Then Steps ──────────────────────────────────────────────────────────────


@then("the ERE responds with a FullRebuildResponse")
def response_is_rebuild(ere_context):
    """Check that a FullRebuildResponse was published."""
    responses = ere_context.broker.get_responses()
    assert len(responses) >= 1
    ere_context.last_response = responses[-1]
    assert ere_context.last_response["type"] == "FullRebuildResponse"


@then(parsers.parse('the response ere_request_id is "{request_id}"'))
def response_has_request_id(ere_context, request_id):
    """Verify the response echoes the request ID."""
    assert ere_context.last_response["ere_request_id"] == request_id


@then(parsers.parse('the response status is "{status}"'))
def response_has_status(ere_context, status):
    """Verify the response status field."""
    assert ere_context.last_response["status"] == status


@then("storage contains no clusters or entities")
def storage_is_empty(ere_context):
    """Verify all data was cleared."""
    assert ere_context.storage.get_all_clusters() == []
    assert ere_context.storage.get_entity(
        "test-src", "test-req-001", "http://www.w3.org/ns/org#Organization"
    ) is None
