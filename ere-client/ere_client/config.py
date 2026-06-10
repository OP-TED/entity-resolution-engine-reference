"""
Configuration Module
====================

Loads and validates client configuration from a YAML file using Pydantic
for schema enforcement and sensible defaults.

The configuration controls three concerns:
    - **Redis connection** — host, port, auth, and channel names for transport
    - **Request defaults** — pre-filled fields for the ``resolve`` CLI command
    - **Response handling** — timeout and poll behaviour for consuming responses

Key Features:
    - All sections are optional with production-ready defaults
    - YAML-based file format for human readability
    - Pydantic validation ensures type correctness at load time
    - Environment-aware: different config files for local vs Docker

Usage:
    Load from a YAML file::

        from ere_client.config import load_config

        config = load_config("config/client_config.yaml")
        print(config.redis.host)       # "localhost"
        print(config.defaults.source_id)  # "ere-client"

    Load with built-in defaults (no file required)::

        config = load_config(None)
        # All fields populated with sensible defaults

Dependencies:
    - pydantic: Schema validation and typed model construction. Chosen for
      its ergonomic API, automatic type coercion, and clear error messages
      when config values are invalid.
    - PyYAML: YAML parsing. Chosen over TOML/JSON for human-friendly nested
      configuration with comments.
"""

from pathlib import Path
from typing import Optional

import yaml
from pydantic import BaseModel, Field


# ─── Configuration Models ────────────────────────────────────────────────────


class RedisConfig(BaseModel):
    """
    Redis connection and channel configuration.

    Encapsulates all parameters needed to establish a Redis connection and
    identifies the two list-based channels used for client ↔ ERE communication.

    Design Rationale:
        Channel names are part of the config (not hardcoded) so that multiple
        ERE instances can coexist on the same Redis server by using different
        channel prefixes.

    Thread Safety:
        This is an immutable data model. Safe to share across threads.

    Example:
        >>> cfg = RedisConfig(host="redis.local", port=6380)
        >>> cfg.request_channel
        'ere:requests'
    """

    # Redis server hostname. Use "localhost" for local dev, "redis" in Docker.
    host: str = "localhost"
    # Redis server port (default 6379 is the Redis standard).
    port: int = 6379
    # Optional Redis password for authenticated deployments.
    password: str | None = None
    # Redis database number (0–15). Allows logical isolation on shared servers.
    db: int = 0
    # Channel (Redis list) where the client publishes resolution requests.
    # The ERE service consumes from this channel via BLPOP.
    request_channel: str = "ere:requests"
    # Channel (Redis list) where the ERE publishes responses.
    # The client consumes from this channel via BLPOP.
    response_channel: str = "ere:responses"


class DefaultsConfig(BaseModel):
    """
    Default values for request fields when not provided via CLI flags.

    These reduce repetitive typing during interactive testing sessions.
    Each field corresponds to a required attribute in the
    ``EntityMentionResolutionRequest`` message schema.

    Design Rationale:
        Defaults are kept in config (not hardcoded in CLI) so that teams
        working with different entity types can customize without code changes.

    Thread Safety:
        This is an immutable data model. Safe to share across threads.

    Example:
        >>> defaults = DefaultsConfig(source_id="my-client")
        >>> defaults.entity_type
        'http://www.w3.org/ns/org#Organization'
    """

    # Identifies this client instance as the request originator.
    source_id: str = "ere-client"
    # Default entity type URI for resolution requests.
    entity_type: str = "http://www.w3.org/ns/org#Organization"
    # Default MIME type for entity content.
    content_type: str = "text/turtle"


class ResponseConfig(BaseModel):
    """
    Response handling parameters for consume operations.

    Controls how long the client waits for responses and how frequently
    it polls in continuous listening mode.

    Design Rationale:
        Separate timeout (single request) from poll_interval (continuous listen)
        because they serve different UX patterns — one is fail-fast, the other
        is a background monitor.

    Thread Safety:
        This is an immutable data model. Safe to share across threads.

    Example:
        >>> resp_cfg = ResponseConfig(timeout=60, poll_interval=2)
        >>> resp_cfg.timeout
        60
    """

    # Maximum seconds to wait for a response after sending a request.
    # If no response arrives within this window, the client reports a timeout.
    timeout: int = Field(default=30, description="Max seconds to wait for a response")
    # Seconds between poll attempts in the `listen` command's continuous mode.
    # Lower values = more responsive but slightly more CPU usage.
    poll_interval: int = Field(default=1, description="Seconds between polls in listen mode")


class ClientConfig(BaseModel):
    """
    Root configuration model for the ERE client.

    Composes all configuration sections into a single validated object.
    All sections are optional and fall back to sensible defaults, allowing
    the client to work without a config file for simple use cases.

    Design Rationale:
        A single root model simplifies dependency injection — pass one object
        instead of scattered parameters. Pydantic's ``model_validate`` handles
        partial YAML (missing sections default gracefully).

    Thread Safety:
        This is an immutable data model. Safe to share across threads.

    Example:
        >>> config = ClientConfig()
        >>> config.redis.host
        'localhost'
        >>> config.defaults.source_id
        'ere-client'
    """

    redis: RedisConfig = Field(default_factory=RedisConfig)
    defaults: DefaultsConfig = Field(default_factory=DefaultsConfig)
    response: ResponseConfig = Field(default_factory=ResponseConfig)


# ─── Loading ─────────────────────────────────────────────────────────────────


def load_config(path: Optional[str | Path] = None) -> ClientConfig:
    """
    Load client configuration from a YAML file.

    If no path is provided, returns a ``ClientConfig`` with all defaults.
    When a path is given, the YAML is parsed and validated through Pydantic.
    Missing sections in the YAML are filled with defaults.

    Args:
        path: Path to the YAML config file. Accepts a string or ``Path``
            object. If ``None``, returns a fully-defaulted configuration.

    Returns:
        A validated ``ClientConfig`` instance with all sections populated.

    Raises:
        FileNotFoundError: If the specified config file does not exist.
        yaml.YAMLError: If the file contains invalid YAML syntax.
        pydantic.ValidationError: If values fail type or constraint validation.

    Example:
        >>> config = load_config("config/client_config.yaml")
        >>> config.redis.port
        6379

        >>> config = load_config(None)
        >>> config.redis.host
        'localhost'
    """
    if path is None:
        return ClientConfig()

    config_path = Path(path)
    if not config_path.exists():
        raise FileNotFoundError(f"Configuration file not found: {config_path}")

    with open(config_path) as f:
        raw = yaml.safe_load(f) or {}

    return ClientConfig.model_validate(raw)
