"""
Messaging Module
================

Provides the transport layer for ERS–ERE communication.
Implements a pluggable interface supporting different backends.

Features:
    - Abstract ``MessageBroker`` interface (Strategy pattern)
    - InMemoryBroker: Zero-dependency testing with test inspection methods
    - RedisBroker: Production-ready Redis LIST-based FIFO transport
    - Automatic JSON serialization/deserialization via Pydantic
    - Graceful error handling for malformed messages

Supported Backends:
    - InMemoryBroker: For testing (no external dependencies)
    - RedisBroker: For production (requires Redis)

Usage:
    from ere.messaging import create_broker, InMemoryBroker
    from ere.config import MessagingConfig

    # Testing
    broker = InMemoryBroker()
    broker.enqueue_request(request_data)
    request = broker.consume_request()

    # Production
    config = MessagingConfig(backend="redis")
    broker = create_broker(config)

Dependencies:
    - redis (optional): Required only for the RedisBroker backend.
      The redis package provides the blocking BLPOP/RPUSH primitives.
    - pydantic (via ere.models): Message validation and serialization.

Architecture:
    Follows the **Strategy Pattern** for backend selection and the
    **Message Queue** pattern for decoupled ERS–ERE communication.
    Redis LISTs provide FIFO ordering with BLPOP blocking consumer semantics.

The messaging layer handles:
    - Publishing responses to the ERS response channel
    - Consuming requests from the ERE request channel
    - Message serialization/deserialization (JSON)
"""

import json
import logging
from abc import ABC, abstractmethod
from collections import deque
from typing import Annotated, Optional, Union

from pydantic import TypeAdapter, Discriminator

from ere.config import MessagingConfig
from ere.models import (
    EREMessage,
    EntityMentionResolutionRequest,
    FullRebuildRequest,
)

logger = logging.getLogger(__name__)

# ─── Discriminated Union for Incoming Messages ───────────────────────────────

# All message types that can arrive on the request channel.
# Pydantic uses the ``type`` field as discriminator to select the correct class.
IncomingMessage = Annotated[
    Union[EntityMentionResolutionRequest, FullRebuildRequest],
    Discriminator("type"),
]

_incoming_adapter: TypeAdapter[IncomingMessage] = TypeAdapter(IncomingMessage)


# ─── Messaging Interface ─────────────────────────────────────────────────────


class MessageBroker(ABC):
    """
    Abstract interface for the messaging transport layer.

    Implementations handle the mechanics of sending and receiving messages
    between ERS and ERE over the configured channels.
    """

    @abstractmethod
    def publish_response(self, message: EREMessage) -> None:
        """
        Publish a response message to the ERS response channel.

        Args:
            message: The response message (resolution result or error).
        """
        ...

    @abstractmethod
    def consume_request(self) -> Optional[EREMessage]:
        """
        Consume the next request from the ERE request channel.

        Returns:
            The next request message (any supported type via discriminated
            union), or None if no message is available within the configured
            poll timeout.
        """
        ...

    @abstractmethod
    def close(self) -> None:
        """Release any resources held by the broker connection."""
        ...


# ─── In-Memory Implementation ────────────────────────────────────────────────


class InMemoryBroker(MessageBroker):
    """
    In-memory message broker for testing.

    Messages are stored in deques, simulating request/response channels
    without requiring external infrastructure.
    """

    def __init__(self) -> None:
        self._request_queue: deque[dict] = deque()
        self._response_queue: deque[dict] = deque()

    def enqueue_request(self, request_data: dict) -> None:
        """
        Enqueue a request (simulates ERS publishing to the request channel).

        Args:
            request_data: Raw JSON-serializable request dictionary.
        """
        self._request_queue.append(request_data)

    def publish_response(self, message: EREMessage) -> None:
        """Publish response to the in-memory response queue."""
        data = message.model_dump(mode="json")
        self._response_queue.append(data)
        logger.info("messaging-publish_response type=%s", message.type)

    def consume_request(self) -> Optional[EREMessage]:
        """Consume next request from the in-memory request queue."""
        if not self._request_queue:
            return None

        raw = self._request_queue.popleft()
        try:
            message = _incoming_adapter.validate_python(raw)
            logger.info("messaging-consume_request type=%s id=%s", message.type, message.ere_request_id)
            return message
        except Exception as e:
            logger.warning("messaging-consume_request PARSE_ERROR: %s", e)
            return None

    def get_responses(self) -> list[dict]:
        """
        Retrieve all published responses (for test assertions).

        Returns:
            List of response dictionaries in publication order.
        """
        return list(self._response_queue)

    def get_last_response(self) -> Optional[dict]:
        """
        Get the most recently published response.

        Returns:
            The last response dictionary, or None if empty.
        """
        return self._response_queue[-1] if self._response_queue else None

    def clear(self) -> None:
        """Clear all queued messages."""
        self._request_queue.clear()
        self._response_queue.clear()

    def close(self) -> None:
        """No-op for in-memory broker."""
        pass


# ─── Redis Implementation ────────────────────────────────────────────────────


class RedisBroker(MessageBroker):
    """
    Redis-backed message broker for production use.

    Uses Redis lists as FIFO queues for request/response channels.
    Requires the `redis` package and a running Redis instance.

    Thread Safety:
        Uses a ConnectionPool so multiple worker threads can publish
        responses concurrently without blocking each other. The consumer
        (BLPOP) uses a dedicated connection from the pool.
    """

    def __init__(self, config: MessagingConfig) -> None:
        """
        Initialize Redis connection pool.

        Args:
            config: Messaging configuration with Redis connection details.
        """
        import redis as redis_lib

        self._config = config
        # Connection pool allows concurrent access from multiple worker threads.
        # max_connections is sized for workers + 1 consumer + headroom.
        self._pool = redis_lib.ConnectionPool(
            host=config.redis.host,
            port=config.redis.port,
            db=config.redis.db,
            password=config.redis.password or None,
            decode_responses=True,
            max_connections=20,
        )
        self._redis = redis_lib.Redis(connection_pool=self._pool)
        self._request_channel = config.redis.request_channel
        self._response_channel = config.redis.response_channel
        self._poll_timeout = config.poll_timeout

    def publish_response(self, message: EREMessage) -> None:
        """Publish response to the Redis response channel (list push).

        Thread-safe: each call gets a connection from the pool, executes
        RPUSH, and returns the connection immediately.
        """
        data = json.dumps(message.model_dump(mode="json"))
        self._redis.rpush(self._response_channel, data)
        logger.info("messaging-publish_response channel=%s type=%s", self._response_channel, message.type)

    def consume_request(self) -> Optional[EREMessage]:
        """
        Consume next request from the Redis request channel (blocking pop).

        Uses BLPOP with the configured poll timeout.
        """
        result = self._redis.blpop(self._request_channel, timeout=self._poll_timeout)
        if result is None:
            return None

        _, raw_data = result
        try:
            data = json.loads(raw_data)
            message = _incoming_adapter.validate_python(data)
            logger.info("messaging-consume_request type=%s id=%s", message.type, message.ere_request_id)
            return message
        except Exception as e:
            logger.warning("messaging-consume_request PARSE_ERROR: %s", e)
            return None

    def close(self) -> None:
        """Close the Redis connection pool and release all connections."""
        self._redis.close()
        self._pool.disconnect()


# ─── Factory ─────────────────────────────────────────────────────────────────


def create_broker(config: MessagingConfig) -> MessageBroker:
    """
    Factory function to create the appropriate message broker from configuration.

    Args:
        config: Messaging configuration section.

    Returns:
        An initialized MessageBroker instance.

    Raises:
        ValueError: If the configured backend is not supported.
    """
    match config.backend:
        case "in_memory":
            return InMemoryBroker()
        case "redis":
            return RedisBroker(config)
        case _:
            raise ValueError(f"Unsupported messaging backend: {config.backend}")
