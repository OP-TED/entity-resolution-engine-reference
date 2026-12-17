"""
Message Models
==============

Pydantic models for the ERS–ERE message contract (client-side mirror).

These models mirror the schema defined in the ERE prototype and are used for:
    - Constructing well-formed resolution requests
    - Parsing and validating responses from the ERE
    - Type-safe access to response fields in tests

Features:
    - Full Pydantic v2 validation with typed fields and constraints
    - Literal type discriminators for polymorphic deserialization
    - RFC-9457 compliant error response structure
    - Immutable domain objects for thread-safe consumption

Usage:
    from ere_client.models import EntityMentionResolutionRequest, EntityMention

    request = EntityMentionResolutionRequest(
        ere_request_id="req-001",
        entity_mention=EntityMention(
            identifiedBy=EntityMentionIdentifier(
                source_id="client-1", request_id="r-1",
                entity_type="http://www.w3.org/ns/org#Organization"),
            content_type="text/plain",
            content="Acme Corp",
        ),
    )

Dependencies:
    - pydantic: Provides runtime validation and JSON serialization.
    - datetime: ISO-8601 timestamp handling.

Contract Reference:
    - ere-service-schema.yaml (EREMessage hierarchy)
    - core-schema.yaml (EntityMention, ClusterReference, etc.)
"""

from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field


# ─── Core Domain Models ──────────────────────────────────────────────────────


class EntityMentionIdentifier(BaseModel):
    """
    The identity triad for an entity mention.

    The combination of (source_id, request_id, entity_type) uniquely identifies
    an entity mention across the entire ERS–ERE system.
    """

    source_id: str
    request_id: str
    entity_type: str


class EntityMention(BaseModel):
    """
    Entity mention payload for resolution requests.

    Contains the serialized entity data along with its identification triad
    and MIME type. The `identifiedBy` field name matches the ERE contract schema.
    """

    identifiedBy: EntityMentionIdentifier
    content_type: str
    content: str
    parsed_representation: Optional[str] = None
    context: Optional[str] = None


class ClusterReference(BaseModel):
    """
    A candidate cluster returned by the ERE with associated scoring.

    The ERE returns a ranked list of these in resolution responses.
    The first candidate (index 0) is the primary assignment.
    """

    cluster_id: str
    confidence_score: float = Field(ge=0.0, le=1.0)
    similarity_score: float = Field(ge=0.0, le=1.0)


# ─── Request Models ──────────────────────────────────────────────────────────


class EntityMentionResolutionRequest(BaseModel):
    """
    Resolution request published to the ERE request channel.

    This is what the client sends to ask the ERE to resolve an entity mention.
    The `type` field acts as a discriminator for polymorphic deserialization.
    """

    type: Literal["EntityMentionResolutionRequest"] = "EntityMentionResolutionRequest"
    ere_request_id: str
    timestamp: Optional[datetime] = None
    entity_mention: EntityMention
    # Advisory constraints (ERE is not obligated to honor these)
    proposed_cluster_ids: Optional[list[str]] = None
    excluded_cluster_ids: Optional[list[str]] = None


# ─── Response Models ─────────────────────────────────────────────────────────


class EntityMentionResolutionResponse(BaseModel):
    """
    Resolution response consumed from the ERE response channel.

    Contains a ranked list of candidate clusters. The first candidate
    (candidates[0]) is the primary assignment — ERS selects positionally.
    """

    type: Literal["EntityMentionResolutionResponse"] = "EntityMentionResolutionResponse"
    ere_request_id: str
    timestamp: Optional[datetime] = None
    entity_mention_id: EntityMentionIdentifier
    candidates: list[ClusterReference]


class EREErrorResponse(BaseModel):
    """
    Error response consumed from the ERE response channel.

    Returned when the ERE cannot process a request (malformed, unsupported type, etc.).
    Structure follows RFC-9457 (Problem Details for HTTP APIs).
    """

    type: Literal["EREErrorResponse"] = "EREErrorResponse"
    ere_request_id: str
    timestamp: Optional[datetime] = None
    error_type: str
    error_title: Optional[str] = None
    error_detail: Optional[str] = None
    error_trace: Optional[str] = None
