"""
Unit Tests — Data Models
=========================

Tests Pydantic model validation, serialization, and type discrimination.
"""

from datetime import datetime, timezone

import pytest

from ere.models import (
    ClusterReference,
    EREErrorResponse,
    EntityMention,
    EntityMentionIdentifier,
    EntityMentionResolutionRequest,
    EntityMentionResolutionResponse,
    FullRebuildRequest,
    FullRebuildResponse,
)


pytestmark = pytest.mark.unit


class TestEntityMentionIdentifier:
    def test_valid_identifier(self):
        emi = EntityMentionIdentifier(
            source_id="TEDSWS",
            request_id="req-001",
            entity_type="http://www.w3.org/ns/org#Organization",
        )
        assert emi.source_id == "TEDSWS"
        assert emi.request_id == "req-001"

    def test_missing_required_field_raises(self):
        with pytest.raises(Exception):
            EntityMentionIdentifier(source_id="s", request_id="r")  # missing entity_type


class TestEntityMention:
    def test_valid_mention(self):
        mention = EntityMention(
            identifiedBy=EntityMentionIdentifier(
                source_id="src", request_id="req", entity_type="type"
            ),
            content_type="text/turtle",
            content="some rdf content",
        )
        assert mention.content_type == "text/turtle"
        assert mention.parsed_representation is None

    def test_alias_population(self):
        """The 'identifiedBy' alias works for deserialization."""
        data = {
            "identifiedBy": {
                "source_id": "src",
                "request_id": "req",
                "entity_type": "type",
            },
            "content_type": "text/plain",
            "content": "data",
        }
        mention = EntityMention.model_validate(data)
        assert mention.identifier.source_id == "src"


class TestClusterReference:
    def test_valid_reference(self):
        ref = ClusterReference(
            cluster_id="cluster-001",
            confidence_score=0.91,
            similarity_score=0.88,
        )
        assert ref.cluster_id == "cluster-001"

    def test_score_out_of_range_raises(self):
        with pytest.raises(Exception):
            ClusterReference(
                cluster_id="c", confidence_score=1.5, similarity_score=0.5
            )


class TestResolutionRequest:
    def test_valid_request(self):
        request = EntityMentionResolutionRequest(
            ere_request_id="req-001",
            entity_mention=EntityMention(
                identifiedBy=EntityMentionIdentifier(
                    source_id="src", request_id="req", entity_type="type"
                ),
                content_type="text/plain",
                content="data",
            ),
        )
        assert request.type == "EntityMentionResolutionRequest"
        assert request.proposed_cluster_ids is None

    def test_type_discriminator(self):
        """The type field is automatically set to the class name."""
        request = EntityMentionResolutionRequest(
            ere_request_id="req-001",
            entity_mention=EntityMention(
                identifiedBy=EntityMentionIdentifier(
                    source_id="src", request_id="req", entity_type="type"
                ),
                content_type="text/plain",
                content="data",
            ),
        )
        serialized = request.model_dump()
        assert serialized["type"] == "EntityMentionResolutionRequest"


class TestResolutionResponse:
    def test_valid_response(self):
        response = EntityMentionResolutionResponse(
            ere_request_id="req-001",
            timestamp=datetime.now(timezone.utc),
            entity_mention_id=EntityMentionIdentifier(
                source_id="src", request_id="req", entity_type="type"
            ),
            candidates=[
                ClusterReference(
                    cluster_id="c1", confidence_score=0.9, similarity_score=0.85
                )
            ],
        )
        assert response.type == "EntityMentionResolutionResponse"
        assert len(response.candidates) == 1


class TestErrorResponse:
    def test_valid_error(self):
        error = EREErrorResponse(
            ere_request_id="req-001",
            error_type="ere.exceptions.MalformedRequestError",
            error_title="Bad request",
        )
        assert error.type == "EREErrorResponse"
        assert error.error_trace is None

    def test_serialization_excludes_none_trace(self):
        error = EREErrorResponse(
            ere_request_id="req-001",
            error_type="SomeError",
            error_title="Title",
        )
        data = error.model_dump(exclude_none=True)
        assert "error_trace" not in data


class TestFullRebuildRequest:
    def test_valid_request(self):
        request = FullRebuildRequest(ere_request_id="rebuild-001")
        assert request.type == "FullRebuildRequest"
        assert request.ere_request_id == "rebuild-001"
        assert request.timestamp is None

    def test_with_timestamp(self):
        ts = datetime.now(timezone.utc)
        request = FullRebuildRequest(ere_request_id="rebuild-002", timestamp=ts)
        assert request.timestamp == ts

    def test_model_validate_from_dict(self):
        data = {"type": "FullRebuildRequest", "ere_request_id": "rebuild-001"}
        request = FullRebuildRequest.model_validate(data)
        assert request.type == "FullRebuildRequest"
        assert request.ere_request_id == "rebuild-001"

    def test_serialization_round_trip(self):
        request = FullRebuildRequest(ere_request_id="rebuild-003")
        data = request.model_dump(mode="json")
        restored = FullRebuildRequest.model_validate(data)
        assert restored.ere_request_id == "rebuild-003"
        assert restored.type == "FullRebuildRequest"

    def test_type_discriminator_value(self):
        request = FullRebuildRequest(ere_request_id="rebuild-004")
        assert request.model_dump()["type"] == "FullRebuildRequest"


class TestFullRebuildResponse:
    def test_valid_response_default_status(self):
        response = FullRebuildResponse(ere_request_id="rebuild-001")
        assert response.type == "FullRebuildResponse"
        assert response.status == "acknowledged"
        assert response.ere_request_id == "rebuild-001"

    def test_custom_status(self):
        response = FullRebuildResponse(
            ere_request_id="rebuild-002", status="completed"
        )
        assert response.status == "completed"

    def test_model_validate_from_dict(self):
        data = {
            "type": "FullRebuildResponse",
            "ere_request_id": "rebuild-001",
            "status": "acknowledged",
        }
        response = FullRebuildResponse.model_validate(data)
        assert response.type == "FullRebuildResponse"
        assert response.status == "acknowledged"

    def test_serialization_round_trip(self):
        response = FullRebuildResponse(
            ere_request_id="rebuild-005",
            timestamp=datetime.now(timezone.utc),
        )
        data = response.model_dump(mode="json")
        restored = FullRebuildResponse.model_validate(data)
        assert restored.ere_request_id == "rebuild-005"
        assert restored.status == "acknowledged"
        assert restored.type == "FullRebuildResponse"

    def test_type_discriminator_value(self):
        response = FullRebuildResponse(ere_request_id="rebuild-006")
        assert response.model_dump()["type"] == "FullRebuildResponse"
