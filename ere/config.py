"""
Configuration Module
====================

Loads and validates ERE configuration from a YAML file.
Provides typed access to all configuration sections via Pydantic models.

Usage:
    from ere.config import load_config
    config = load_config("config/ere_config.yaml")
    print(config.clustering.similarity_threshold)
"""

import os
from pathlib import Path
from typing import Optional

import yaml
from pydantic import BaseModel, Field


# ─── Configuration Models ────────────────────────────────────────────────────


class ServiceConfig(BaseModel):
    """Identity and capability declaration for this ERE instance."""

    name: str = "ere-prototype"
    version: str = "0.1.0"
    supported_entity_types: list[str] = Field(
        default_factory=lambda: ["http://www.w3.org/ns/org#Organization"]
    )


class RedisConnectionConfig(BaseModel):
    """Redis connection parameters."""

    host: str = "localhost"
    port: int = 6379
    db: int = 0
    password: str | None = None
    request_channel: str = "ere:requests"
    response_channel: str = "ere:responses"


class MessagingConfig(BaseModel):
    """Messaging/transport layer configuration."""

    backend: str = "in_memory"  # "redis" or "in_memory"
    redis: RedisConnectionConfig = Field(default_factory=RedisConnectionConfig)
    poll_timeout: int = 5


class ClusteringConfig(BaseModel):
    """Parameters controlling the clustering/resolution algorithm."""

    similarity_threshold: float = Field(
        default=0.75, ge=0.0, le=1.0, description="Minimum similarity to join a cluster"
    )
    confidence_threshold: float = Field(
        default=0.5, ge=0.0, le=1.0, description="Minimum confidence to include in candidates"
    )
    max_candidates: int = Field(
        default=5, ge=1, description="Maximum candidate clusters per response"
    )
    similarity_algorithm: str = Field(
        default="cosine", description="Algorithm: cosine, jaccard, levenshtein"
    )


class StorageMongoConfig(BaseModel):
    """
    MongoDB storage backend parameters.

    Note on licensing: MongoDB 8.x is licensed under SSPL (Server Side Public License).
    The SSPL is not an OSI-approved open-source license. If SSPL is a concern for your
    deployment, consider using FerretDB (Apache 2.0 licensed) as a drop-in replacement.
    FerretDB support is on the roadmap.
    """

    uri: str = Field(
        default="mongodb://localhost:27017",
        description="MongoDB connection URI (supports authentication, replica sets, etc.)",
    )
    database: str = Field(
        default="ere_prototype",
        description="Database name for ERE collections",
    )
    # Collection names
    entities_collection: str = "entities"
    clusters_collection: str = "clusters"


class StoragePostgresConfig(BaseModel):
    """
    PostgreSQL + pgvector storage backend parameters.

    Uses pgvector extension for efficient vector similarity search.
    Requires PostgreSQL 15+ with the pgvector extension installed.
    """

    host: str = "localhost"
    port: int = 5432
    database: str = "ere_prototype"
    user: str = "ere"
    password: str = ""
    # pgvector embedding dimension (must match your embedding model output)
    vector_dimension: int = Field(
        default=384,
        description="Dimension of vector embeddings for pgvector similarity search",
    )
    # Schema name for ERE tables
    db_schema: str = "public"


class StorageConfig(BaseModel):
    """
    Cluster and entity persistence configuration.

    Supported backends:
        - "in_memory": Fast, no persistence (testing/development)
        - "mongodb": MongoDB 8.x document store (SSPL licensed)
        - "postgres": PostgreSQL + pgvector for vector similarity search
    """

    backend: str = "in_memory"  # "in_memory", "mongodb", "postgres"
    mongodb: StorageMongoConfig = Field(default_factory=StorageMongoConfig)
    postgres: StoragePostgresConfig = Field(default_factory=StoragePostgresConfig)


class LoggingConfig(BaseModel):
    """Logging configuration."""

    level: str = "INFO"
    format: str = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
    # Traffic logging: when enabled, logs full message payloads for incoming/outgoing traffic
    traffic_log_payloads: bool = Field(
        default=True, description="Log full JSON payloads for incoming/outgoing messages"
    )
    # Maximum content length to include in traffic logs (truncates entity content)
    traffic_log_max_content_length: int = Field(
        default=500, description="Max chars of entity content to show in traffic logs"
    )


class LimitsConfig(BaseModel):
    """Operational limits to protect the service."""

    max_content_size: int = Field(default=1048576, description="Max content size in bytes")
    processing_timeout: int = Field(default=25, description="Processing timeout in seconds")


class EREConfig(BaseModel):
    """
    Root configuration model for the ERE prototype.

    All sections are optional and fall back to sensible defaults,
    allowing minimal configuration files for simple deployments.
    """

    service: ServiceConfig = Field(default_factory=ServiceConfig)
    messaging: MessagingConfig = Field(default_factory=MessagingConfig)
    clustering: ClusteringConfig = Field(default_factory=ClusteringConfig)
    storage: StorageConfig = Field(default_factory=StorageConfig)
    logging: LoggingConfig = Field(default_factory=LoggingConfig)
    limits: LimitsConfig = Field(default_factory=LimitsConfig)


# ─── Loading ─────────────────────────────────────────────────────────────────


def load_config(path: Optional[str | Path] = None) -> EREConfig:
    """
    Load ERE configuration from a YAML file.

    Args:
        path: Path to the YAML config file. If None, returns default config.

    Returns:
        Validated EREConfig instance.

    Raises:
        FileNotFoundError: If the specified config file does not exist.
        yaml.YAMLError: If the file contains invalid YAML.
        pydantic.ValidationError: If values fail validation constraints.
    """
    if path is None:
        return EREConfig()

    config_path = Path(path)
    if not config_path.exists():
        raise FileNotFoundError(f"Configuration file not found: {config_path}")

    with open(config_path) as f:
        raw = yaml.safe_load(f) or {}

    config = EREConfig.model_validate(raw)

    # Allow container/runtime overrides for Redis connectivity without
    # requiring a separate YAML file for every deployment target.
    redis_host = os.getenv("ERE_REDIS_HOST")
    if redis_host:
        config.messaging.redis.host = redis_host

    redis_port = os.getenv("ERE_REDIS_PORT")
    if redis_port:
        config.messaging.redis.port = int(redis_port)

    redis_db = os.getenv("ERE_REDIS_DB")
    if redis_db:
        config.messaging.redis.db = int(redis_db)

    redis_password = os.getenv("ERE_REDIS_PASSWORD")
    if redis_password:
        config.messaging.redis.password = redis_password

    mongodb_uri = os.getenv("ERE_MONGODB_URI")
    if mongodb_uri:
        config.storage.mongodb.uri = mongodb_uri

    mongodb_database = os.getenv("ERE_MONGODB_DATABASE")
    if mongodb_database:
        config.storage.mongodb.database = mongodb_database

    return config
