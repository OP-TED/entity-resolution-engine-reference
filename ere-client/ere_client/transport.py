"""
Transport Module
================

Handles Redis communication between the client and the ERE service.

Features:
    - RPUSH-based request publishing (append to list)
    - BLPOP-based response consumption (blocking pop)
    - Continuous streaming via generator (``consume_responses_stream``)
    - Connection health checking (PING)
    - Queue inspection and flushing utilities

The transport layer uses Redis lists as FIFO queues:
    - RPUSH to publish messages (append to the end of the list)
    - BLPOP to consume messages (blocking pop from the front)

This matches the ERE prototype's messaging implementation, ensuring
messages are processed in order and consumers block efficiently.

Usage:
    from ere_client.config import RedisConfig
    from ere_client.transport import RedisTransport

    transport = RedisTransport(RedisConfig(host="localhost"))
    transport.publish_request({"type": "EntityMentionResolutionRequest", ...})
    response = transport.consume_response(timeout=30)

Dependencies:
    - redis: The redis-py client library. Used for its BLPOP/RPUSH
      primitives and connection pooling. Requires Redis server 5.0+.
    - json (stdlib): JSON serialization for message payloads.

Architecture:
    Follows the **Gateway** pattern: encapsulates all Redis communication
    details behind a simple publish/consume interface. The ERE service uses
    the same Redis list pattern on its side (via RedisBroker), ensuring
    interoperability.
"""

import json
from typing import Optional

import redis as redis_lib

from ere_client.config import RedisConfig


class RedisTransport:
    """
    Redis-based transport for sending requests and receiving responses.

    Uses Redis lists as FIFO queues (RPUSH to publish, BLPOP to consume),
    matching the ERE prototype's messaging implementation.

    Thread safety: Each RedisTransport instance holds its own connection.
    Do not share instances across threads without synchronization.
    """

    def __init__(self, config: RedisConfig) -> None:
        """
        Initialize Redis connection.

        Args:
            config: Redis connection parameters (host, port, db, channels).

        Raises:
            redis.ConnectionError: If Redis is unreachable (on first operation, not here).
        """
        self._config = config
        self._redis = redis_lib.Redis(
            host=config.host,
            port=config.port,
            db=config.db,
            password=config.password or None,
            decode_responses=True,
        )
        self._request_channel = config.request_channel
        self._response_channel = config.response_channel

    def publish_request(self, request_data: dict) -> None:
        """
        Publish a resolution request to the ERE request channel.

        The request is serialized to JSON and appended to the Redis list.
        The ERE service consumes from this list using BLPOP.

        Args:
            request_data: JSON-serializable request dictionary conforming
                          to the EntityMentionResolutionRequest schema.
        """
        payload = json.dumps(request_data, default=str)
        self._redis.rpush(self._request_channel, payload)

    def consume_response(self, timeout: int = 30) -> Optional[dict]:
        """
        Consume a single response from the ERE response channel.

        Blocks until a response is available or the timeout expires.
        Uses BLPOP for efficient blocking without busy-waiting.

        Args:
            timeout: Maximum seconds to wait for a response.

        Returns:
            Parsed response dictionary, or None if timeout reached.
        """
        result = self._redis.blpop(self._response_channel, timeout=timeout)
        if result is None:
            return None
        # BLPOP returns (channel_name, value) tuple
        _, raw = result
        return json.loads(raw)

    def consume_responses_stream(self, poll_interval: int = 1):
        """
        Generator that yields responses continuously.

        Useful for the `listen` command that monitors the response channel
        indefinitely. Yields each response as it arrives.

        Args:
            poll_interval: Seconds to block on each BLPOP attempt.
                           Acts as the granularity for interrupt checking.

        Yields:
            Parsed response dictionaries as they arrive.
        """
        while True:
            result = self._redis.blpop(self._response_channel, timeout=poll_interval)
            if result is not None:
                _, raw = result
                yield json.loads(raw)

    def ping(self) -> bool:
        """
        Check if Redis is reachable.

        Returns:
            True if Redis responds to PING, False otherwise.
        """
        try:
            return self._redis.ping()
        except Exception:
            return False

    def queue_length(self, channel: str) -> int:
        """
        Get the current number of messages in a Redis list/queue.

        Args:
            channel: The Redis list key to check.

        Returns:
            Number of messages currently in the queue.
        """
        return self._redis.llen(channel)

    def flush_channel(self, channel: str) -> int:
        """
        Remove all messages from a channel (Redis list).

        This is a destructive operation — messages cannot be recovered.

        Args:
            channel: The Redis list key to flush.

        Returns:
            Number of messages that were in the queue before flushing.
        """
        length = self._redis.llen(channel)
        self._redis.delete(channel)
        return length

    def close(self) -> None:
        """Close the Redis connection and release resources."""
        self._redis.close()
