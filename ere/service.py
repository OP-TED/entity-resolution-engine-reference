"""
Service Module
==============

Top-level orchestration layer that ties together messaging, engine, and storage.
The EREService is the main entry point for processing resolution requests.

Features:
    - Full request lifecycle management (validate → resolve → respond)
    - Three-tier error handling (domain errors, malformed input, unexpected failures)
    - Traffic logging for observability and debugging
    - RFC-9457 compliant error responses

Usage:
    from ere.service import EREService
    from ere.config import load_config

    config = load_config("config/ere_config.yaml")
    service = EREService(config, engine, broker, storage)
    service.process_request(request)

Dependencies:
    - ere.engine: The resolution engine that performs clustering decisions.
    - ere.messaging: Message broker for consuming requests and publishing responses.
    - ere.storage: Persistence layer for entities and clusters.
    - ere.traffic: Traffic payload logger for development debugging.

Architecture:
    Follows the **Service Layer** pattern: the EREService encapsulates the
    full request processing workflow, coordinating between the messaging layer
    (input/output), the engine (business logic), and storage (persistence).
    Error handling uses the **Error Response** pattern from RFC-9457.

Responsibilities:
    - Validate incoming requests (schema, entity type support, content size)
    - Delegate resolution to the engine
    - Construct and publish response messages
    - Handle errors gracefully and return EREErrorResponse when appropriate
    - Log all incoming/outgoing traffic for observability
"""

import logging
import time
import traceback
from datetime import datetime, timezone

from ere.config import EREConfig
from ere.engine import ResolutionEngine
from ere.entity_types import EntityTypeRegistry
from ere.messaging import MessageBroker
from ere.models import (
    EREErrorResponse,
    EntityMentionResolutionRequest,
    EntityMentionResolutionResponse,
    FullRebuildRequest,
    FullRebuildResponse,
)
from ere.storage import StorageBackend
from ere.traffic import TrafficLogger

logger = logging.getLogger(__name__)


# ─── Custom Exceptions ───────────────────────────────────────────────────────


class UnsupportedEntityTypeError(Exception):
    """Raised when a request contains an entity type not supported by this ERE."""

    pass


class ContentTooLargeError(Exception):
    """Raised when entity content exceeds the configured size limit."""

    pass


class MalformedRequestError(Exception):
    """Raised when a request fails structural validation."""

    pass


# ─── Service ─────────────────────────────────────────────────────────────────


class EREService:
    """
    Entity Resolution Engine service.

    Orchestrates the full request processing lifecycle:
    1. Receive request from messaging layer
    2. Validate request (entity type, content size, structure)
    3. Delegate to resolution engine
    4. Construct response message
    5. Publish response via messaging layer

    The service is designed to be called from a consumer loop (see main.py)
    or directly in tests.
    """

    def __init__(
        self,
        config: EREConfig,
        engine: ResolutionEngine,
        broker: MessageBroker,
        storage: StorageBackend,
    ):
        """
        Initialize the ERE service.

        Args:
            config: Full ERE configuration.
            engine: The resolution engine instance.
            broker: The message broker for publishing responses.
            storage: The storage backend (shared with engine).
        """
        self._config = config
        self._engine = engine
        self._broker = broker
        self._storage = storage
        self._entity_type_registry = EntityTypeRegistry(config.service.supported_entity_types)
        self._traffic = TrafficLogger(config.logging)

    def process_request(self, request: EntityMentionResolutionRequest) -> None:
        """
        Process a single resolution request end-to-end.

        Validates the request, runs resolution, and publishes the response
        (either a successful resolution or an error).

        Args:
            request: The incoming resolution request from ERS.
        """
        # Log incoming traffic
        self._traffic.log_incoming(request)
        self._traffic.log_payload_json("INCOMING", request)

        logger.info(
            "service-process_request START id=%s src=%s req=%s content_type=%s",
            request.ere_request_id,
            request.entity_mention.identifier.source_id,
            request.entity_mention.identifier.request_id,
            request.entity_mention.content_type,
        )

        try:
            # Step 1: Validate the request
            self._validate_request(request)
            logger.info("service-process_request VALIDATED id=%s", request.ere_request_id)

            start_time = time.monotonic()

            # Step 2: Run resolution
            result = self._engine.resolve(
                entity_mention=request.entity_mention,
                proposed_cluster_ids=request.proposed_cluster_ids,
                excluded_cluster_ids=request.excluded_cluster_ids,
            )

            elapsed = time.monotonic() - start_time
            if elapsed > self._config.limits.processing_timeout:
                logger.warning(
                    "service-process_request SLOW id=%s elapsed=%.1fs timeout=%ds",
                    request.ere_request_id, elapsed, self._config.limits.processing_timeout,
                )

            # Step 3: Construct success response
            response = EntityMentionResolutionResponse(
                ere_request_id=request.ere_request_id,
                timestamp=datetime.now(timezone.utc),
                entity_mention_id=result.entity_mention_id,
                candidates=result.candidates,
            )

            # Step 4: Publish response
            self._broker.publish_response(response)

            # Log outgoing traffic
            self._traffic.log_outgoing(response)
            self._traffic.log_payload_json("OUTGOING", response)

            logger.info(
                "service-process_request DONE id=%s candidates=%d",
                request.ere_request_id,
                len(result.candidates),
            )

        except UnsupportedEntityTypeError as e:
            self._publish_error(
                request=request,
                error_type="ere.exceptions.UnsupportedEntityTypeError",
                error_title="Unsupported entity type",
                error_detail=str(e),
            )

        except ContentTooLargeError as e:
            self._publish_error(
                request=request,
                error_type="ere.exceptions.ContentTooLargeError",
                error_title="Entity content exceeds size limit",
                error_detail=str(e),
            )

        except MalformedRequestError as e:
            self._publish_error(
                request=request,
                error_type="ere.exceptions.MalformedRequestError",
                error_title="Malformed resolution request",
                error_detail=str(e),
            )

        except Exception as e:
            # Catch-all for unexpected errors
            logger.exception("Unexpected error processing request %s", request.ere_request_id)
            self._publish_error(
                request=request,
                error_type=type(e).__qualname__,
                error_title="Internal processing error",
                error_detail=str(e),
                include_trace=self._config.logging.level == "DEBUG",
            )

    def process_rebuild(self, request: FullRebuildRequest) -> None:
        """
        Process a full rebuild request.

        Clears all stored data (clusters and entities) and publishes a
        FullRebuildResponse acknowledgment to the response channel.

        Args:
            request: The incoming rebuild request from ERS.
        """
        logger.info(
            "service-process_rebuild START id=%s",
            request.ere_request_id,
        )

        self._storage.clear_all()

        response = FullRebuildResponse(
            ere_request_id=request.ere_request_id,
            timestamp=datetime.now(timezone.utc),
            status="acknowledged",
        )

        self._broker.publish_response(response)

        logger.info(
            "service-process_rebuild DONE id=%s status=acknowledged",
            request.ere_request_id,
        )

    def _validate_request(self, request: EntityMentionResolutionRequest) -> None:
        """
        Validate a resolution request before processing.

        Checks:
            - Entity type is supported by this ERE (accepts both short names and full URIs)
            - Content size is within limits
            - Required fields are present and non-empty

        Normalizes the entity_type to its canonical short name so downstream
        code (engine, storage) uses a consistent key regardless of input format.

        Args:
            request: The request to validate.

        Raises:
            UnsupportedEntityTypeError: If entity type is not in supported list.
            ContentTooLargeError: If content exceeds max size.
            MalformedRequestError: If required fields are missing/empty.
        """
        entity_type = request.entity_mention.identifier.entity_type

        # Check entity type support and normalize to canonical short name
        if not self._entity_type_registry.is_supported(entity_type):
            raise UnsupportedEntityTypeError(
                f"Entity type '{entity_type}' is not supported. "
                f"Supported types: {self._entity_type_registry.supported_short_names()}"
            )

        # Normalize entity_type in-place so downstream code uses consistent key
        normalized = self._entity_type_registry.normalize(entity_type)
        request.entity_mention.identifier.entity_type = normalized

        # Check content size
        content_size = len(request.entity_mention.content.encode("utf-8"))
        max_size = self._config.limits.max_content_size
        if content_size > max_size:
            raise ContentTooLargeError(
                f"Content size {content_size} bytes exceeds limit of {max_size} bytes"
            )

        # Check required content is non-empty
        if not request.entity_mention.content.strip():
            raise MalformedRequestError("Entity mention content must not be empty")

    def _publish_error(
        self,
        request: EntityMentionResolutionRequest,
        error_type: str,
        error_title: str,
        error_detail: str | None = None,
        include_trace: bool = False,
    ) -> None:
        """
        Construct and publish an error response.

        Args:
            request: The original request that caused the error.
            error_type: Error type identifier (exception FQN).
            error_title: Brief human-readable error message.
            error_detail: Detailed error explanation.
            include_trace: Whether to include stack trace (debug only).
        """
        error_response = EREErrorResponse(
            ere_request_id=request.ere_request_id,
            timestamp=datetime.now(timezone.utc),
            error_type=error_type,
            error_title=error_title,
            error_detail=error_detail,
            error_trace=traceback.format_exc() if include_trace else None,
        )

        self._broker.publish_response(error_response)

        # Log outgoing error traffic
        self._traffic.log_outgoing(error_response)
        self._traffic.log_payload_json("OUTGOING ERROR", error_response)

        logger.warning(
            "Published error response for %s: %s — %s",
            request.ere_request_id,
            error_type,
            error_title,
        )
