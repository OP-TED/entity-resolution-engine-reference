"""
Data Models Module
==================

Pydantic models implementing the ERS–ERE message contract for entity resolution.
These mirror the schema defined in entity-resolution-spec and provide runtime
validation, JSON serialization/deserialization, and type discrimination via
the ``type`` field discriminator pattern.

Features:
    - Full Pydantic v2 validation with typed fields and constraints
    - Polymorphic message deserialization via ``type`` discriminator
    - Immutable domain objects (EntityMentionIdentifier, ClusterReference)
    - RFC-9457 compliant error responses
    - Alias support for ERS JSON field names (e.g., ``identifiedBy``)

Usage:
    from ere.models import EntityMentionResolutionRequest, EntityMention

    request = EntityMentionResolutionRequest(
        ere_request_id="req-001",
        entity_mention=EntityMention(
            identifiedBy={"source_id": "src-1", "request_id": "r-1",
                          "entity_type": "http://www.w3.org/ns/org#Organization"},
            content_type="text/plain",
            content="Acme Corp",
        ),
    )
    print(request.model_dump_json())

Contract Reference:
    - ere-service-schema.yaml (EREMessage hierarchy)
    - core-schema.yaml (EntityMention, ClusterReference, etc.)

Dependencies:
    - pydantic: Chosen for its runtime validation, JSON schema generation,
      and field aliasing support, which maps directly to the ERS contract.
    - datetime: Standard library for ISO-8601 timestamp handling.

Architecture:
    The module follows the **Typed Message** pattern: a base EREMessage class
    defines the common envelope (type, ere_request_id, timestamp), and concrete
    subclasses add payload-specific fields. This enables polymorphic dispatch
    on the ``type`` field during deserialization.
"""

from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field


# ─── Core Domain Models ──────────────────────────────────────────────────────


class EntityMentionIdentifier(BaseModel):
    """
    The identity triad for an entity mention.

    As per the ERS contract, the combination of (source_id, request_id, entity_type)
    uniquely identifies an entity mention across the entire system. A deterministic
    canonical identifier can always be derived from this triad.
    """

    source_id: str = Field(..., description="ID/URI of the ERS client that originated the request")
    request_id: str = Field(..., description="Unique request ID within source + entity_type scope")
    entity_type: str = Field(..., description="Entity type URI (e.g., org:Organization)")


class EntityMention(BaseModel):
    """
    A representation of a real-world entity as provided by the ERS.

    Contains the entity data in a serialized format (RDF/Turtle, JSON-LD, etc.)
    along with metadata for identification and parsing.
    """

    identifier: EntityMentionIdentifier = Field(
        ..., alias="identifiedBy", description="The identification triad"
    )
    content_type: str = Field(
        ..., description="MIME type of content (e.g., text/turtle, application/ld+json)"
    )
    content: str = Field(..., description="Serialized entity data")
    parsed_representation: Optional[str] = Field(
        default=None, description="Optional JSON representation of parsed entity data"
    )
    context: Optional[str] = Field(
        default=None, description="Optional context reference (e.g., notice or document ID)"
    )

    model_config = {"populate_by_name": True}


class ClusterReference(BaseModel):
    """
    A reference to a cluster with associated scoring.

    Represents the association between an entity mention and a cluster of equivalence.
    The ERE returns these as candidates in resolution responses.
    """

    cluster_id: str = Field(..., description="Unique identifier of the cluster")
    confidence_score: float = Field(
        ..., ge=0.0, le=1.0, description="Confidence in equivalence (0–1)"
    )
    similarity_score: float = Field(
        ..., ge=0.0, le=1.0, description="Pairwise similarity metric (0–1)"
    )


# ─── Message Base ────────────────────────────────────────────────────────────


class EREMessage(BaseModel):
    """
    Root abstraction for all ERS–ERE messages.

    The `type` field acts as a discriminator for polymorphic deserialization,
    allowing consumers to determine the concrete message class from JSON.
    """

    type: str = Field(..., description="Message type discriminator")
    ere_request_id: str = Field(
        ...,
        description=(
            "Unique ERE request ID for correlation. "
            "Notification responses use 'ereNotification:' prefix."
        ),
    )
    timestamp: Optional[datetime] = Field(
        default=None, description="ISO-8601 message creation time"
    )


# ─── Request Messages ────────────────────────────────────────────────────────


class EntityMentionResolutionRequest(EREMessage):
    """
    Resolution request sent by ERS to the ERE.

    Contains the entity mention to resolve, plus optional advisory constraints
    (proposed/excluded clusters) that the ERE may consider but is not obligated to honor.
    """

    type: Literal["EntityMentionResolutionRequest"] = "EntityMentionResolutionRequest"
    entity_mention: EntityMention = Field(..., description="The entity mention to resolve")
    proposed_cluster_ids: Optional[list[str]] = Field(
        default=None,
        description="Advisory: clusters the ERE may try to assign the entity to",
    )
    excluded_cluster_ids: Optional[list[str]] = Field(
        default=None,
        description="Advisory: clusters the ERE should avoid (e.g., curator rejections)",
    )


# ─── Response Messages ───────────────────────────────────────────────────────


class EntityMentionResolutionResponse(EREMessage):
    """
    Resolution response returned by the ERE.

    Contains a ranked list of candidate clusters. The first candidate (candidates[0])
    is the primary assignment — ERS selects positionally without re-ranking.
    """

    type: Literal["EntityMentionResolutionResponse"] = "EntityMentionResolutionResponse"
    entity_mention_id: EntityMentionIdentifier = Field(
        ..., description="Identifier of the resolved entity mention"
    )
    candidates: list[ClusterReference] = Field(
        ..., description="Ranked candidate clusters (best match first)"
    )


class EREErrorResponse(EREMessage):
    """
    Error response returned by the ERE when processing fails.

    Structure follows RFC-9457 (Problem Details for HTTP APIs).
    The error_trace field should NOT be populated in production.
    """

    type: Literal["EREErrorResponse"] = "EREErrorResponse"
    error_type: str = Field(..., description="Error type / exception class FQN")
    error_title: Optional[str] = Field(
        default=None, description="Brief human-readable error message"
    )
    error_detail: Optional[str] = Field(
        default=None, description="Detailed error explanation"
    )
    error_trace: Optional[str] = Field(
        default=None, description="Stack trace (debugging only, not for production)"
    )


# ─── Rebuild Messages ────────────────────────────────────────────────────────


class FullRebuildRequest(EREMessage):
    """
    Request to clear all stored data and rebuild from scratch.

    When the ERS sends this message, the ERE must clear all clusters and
    entity mentions from storage and acknowledge with a FullRebuildResponse.
    The exact semantics are implementation-dependent but the system must
    acknowledge receipt.
    """

    type: Literal["FullRebuildRequest"] = "FullRebuildRequest"


class FullRebuildResponse(EREMessage):
    """
    Acknowledgment response for a FullRebuildRequest.

    Confirms that the ERE has received the rebuild request and cleared
    its internal state. The status field indicates the outcome.
    """

    type: Literal["FullRebuildResponse"] = "FullRebuildResponse"
    status: str = Field(
        default="acknowledged",
        description="Outcome status of the rebuild operation",
    )
