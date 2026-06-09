"""
Configuration Module
====================

Loads and validates client configuration from a YAML file.
Provides typed access to all configuration sections via Pydantic models.

The configuration controls:
    - Redis connection parameters (host, port, channel names)
    - Default values for request fields (source_id, entity_type, content_type)
    - Response handling behaviour (timeout, poll interval)

Usage:
    from ere_client.config import load_config

    # Load from file
    config = load_config("config/client_config.yaml")

    # Load defaults (no file needed)
    config = load_config(None)
"""

from pathlib import Path
from typing import Optional

import yaml
from pydantic import BaseModel, Field


# ─── Configuration Models ────────────────────────────────────────────────────


class RedisConfig(BaseModel):
    """
    Redis connection parameters.

    The channel names must match the ERE service configuration for
    messages to flow correctly between client and engine.
    """

    # Redis server hostname. Use "localhost" for local dev, "redis" in Docker.
    host: str = "localhost"
    # Redis server port.
    port: int = 6379
    # Optional Redis password for authenticated deployments.
    password: str | None = None
    # Redis database number (0–15).
    db: int = 0
    # Channel (Redis list) where the client publishes resolution requests.
    # The ERE consumes from this channel.
    request_channel: str = "ere:requests"
    # Channel (Redis list) where the ERE publishes responses.
    # The client consumes from this channel.
    response_channel: str = "ere:responses"


class DefaultsConfig(BaseModel):
    """
    Default values for request fields when not provided via CLI flags.

    These are used by the `resolve` command to fill in fields that the user
    doesn't explicitly specify, reducing repetitive typing during testing.
    """

    # Identifies this client instance as the request originator.
    source_id: str = "ere-client"
    # Default entity type URI for resolution requests.
    entity_type: str = "http://www.w3.org/ns/org#Organization"
    # Default MIME type for entity content.
    content_type: str = "text/turtle"


class ResponseConfig(BaseModel):
    """
    Response handling parameters.

    Controls how long the client waits for responses and how frequently
    it polls in continuous listening mode.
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

    All sections are optional and fall back to sensible defaults,
    allowing the client to work without a config file for simple use cases.
    """

    redis: RedisConfig = Field(default_factory=RedisConfig)
    defaults: DefaultsConfig = Field(default_factory=DefaultsConfig)
    response: ResponseConfig = Field(default_factory=ResponseConfig)


# ─── Loading ─────────────────────────────────────────────────────────────────


def load_config(path: Optional[str | Path] = None) -> ClientConfig:
    """
    Load client configuration from a YAML file.

    Args:
        path: Path to the YAML config file. If None, returns defaults.

    Returns:
        Validated ClientConfig instance.

    Raises:
        FileNotFoundError: If the specified config file does not exist.
        yaml.YAMLError: If the file contains invalid YAML.
        pydantic.ValidationError: If values fail validation constraints.
    """
    if path is None:
        return ClientConfig()

    config_path = Path(path)
    if not config_path.exists():
        raise FileNotFoundError(f"Configuration file not found: {config_path}")

    with open(config_path) as f:
        raw = yaml.safe_load(f) or {}

    return ClientConfig.model_validate(raw)
