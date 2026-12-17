"""
Configuration Module
====================

Loads and validates ERE service configuration from a YAML file, providing
typed access to all configuration sections via Pydantic models with sensible
defaults.

Features:
    - YAML-based configuration with full Pydantic validation
    - ``${VAR}`` / ``${VAR:-default}`` placeholder expansion inside the YAML,
      resolved from environment variables (a `.env` file is loaded first and
      takes precedence over any same-named variables already in the shell)
    - Environment variable overrides for container/CI deployments
    - Sensible defaults for every parameter (zero-config startup)
    - Type-safe access to messaging, storage, clustering, embedding, and logging settings
    - Support for multiple storage backends (InMemory, MongoDB, PostgreSQL + pgvector)
    - Support for multiple messaging backends (InMemory, Redis)

Usage:
    from ere.config import load_config

    # Load from a specific YAML file
    config = load_config("config/ere_config.yaml")
    print(config.clustering.similarity_threshold)

    # Use defaults (no file needed)
    config = load_config()

Environment Variable Substitution:
    Any scalar value in the YAML file may reference an environment variable:

        redis:
          password: "${REDIS_PASSWORD}"          # required, errors if unset
          host: "${REDIS_HOST:-localhost}"        # optional, falls back to default

    Before substitution, a `.env` file is loaded (searched for starting at the
    current working directory and walking up, same as Docker Compose). Values
    defined in `.env` override variables already present in the environment,
    so a developer's `.env` always wins over stray shell exports.

Dependencies:
    - pydantic: Provides runtime validation, default values, and serialization
      for all configuration sections. Chosen for its ergonomic API and strong
      typing support over alternatives like dataclasses or attrs.
    - PyYAML: Parses YAML configuration files. YAML is preferred over JSON/TOML
      for human-readable, comment-friendly configuration.
    - python-dotenv: Loads `.env` files into the process environment before
      YAML placeholders are resolved.

Architecture:
    The module follows the **Configuration as Code** pattern: all runtime behavior
    is driven by a single EREConfig root model, loaded once at startup and passed
    through the dependency chain. Environment variable overrides provide a layer of
    deployment flexibility without requiring separate config files per environment.
"""

import os
import re
from pathlib import Path
from typing import Literal, Optional

import yaml
from dotenv import find_dotenv, load_dotenv
from pydantic import BaseModel, Field, model_validator


# ─── Configuration Models ────────────────────────────────────────────────────


class ServiceConfig(BaseModel):
    """Identity and capability declaration for this ERE instance.

    Defines the service name, version, and the set of entity types this
    instance is configured to resolve. The supported entity types list is
    checked at request time — mentions with types not in this list are
    rejected with an UnsupportedEntityTypeError.

    Design Rationale:
        Separating service identity from runtime behavior allows multiple
        ERE instances to coexist with different capabilities (e.g., one
        handles organizations, another handles persons).
    """

    name: str = "entity-resolution-engine"
    version: str = "1.0.0"
    supported_entity_types: list[str] = Field(
        default_factory=lambda: ["http://www.w3.org/ns/org#Organization"]
    )


class RedisConnectionConfig(BaseModel):
    """Redis connection parameters for the messaging transport layer.

    Defines host, port, authentication, and channel names for the Redis-based
    message broker. Channel names use the ``ere:`` namespace prefix by default.

    Thread Safety:
        This is a pure data class (Pydantic model) and is safe to share
        across threads. The actual Redis connection is managed by the
        RedisBroker class.
    """

    host: str = "localhost"
    port: int = 6379
    db: int = 0
    password: str | None = None
    request_channel: str = "ere:requests"
    response_channel: str = "ere:responses"


class MessagingConfig(BaseModel):
    """Messaging/transport layer configuration.

    Selects between an in-memory broker (for testing/single-process use)
    and a Redis broker (for distributed deployments). The poll_timeout
    controls BLPOP blocking duration on the Redis consumer.

    Design Rationale:
        The backend abstraction allows integration tests to run without
        external infrastructure while production uses Redis for decoupled
        communication between the ERE client and service.
    """

    backend: str = "in_memory"  # "redis" or "in_memory"
    redis: RedisConnectionConfig = Field(default_factory=RedisConnectionConfig)
    poll_timeout: int = 5


class ClusteringConfig(BaseModel):
    """Parameters controlling the clustering/resolution algorithm.

    These thresholds and limits govern how the ResolutionEngine decides
    whether an entity mention should join an existing cluster or start a
    new singleton cluster.

    Design Rationale:
        Exposing these as configuration allows experimentation with
        different threshold values without code changes — essential
        for iterative tuning based on evaluation results.

    Args (Fields):
        similarity_threshold: Minimum pairwise similarity score required
            for an entity to be assigned to an existing cluster.
        confidence_threshold: Minimum confidence required for a cluster
            to appear in the response candidate list.
        max_candidates: Maximum number of candidate clusters returned
            in a resolution response.
        similarity_algorithm: Which similarity function to use. One of
            "cosine", "jaccard", or "levenshtein".
    """

    similarity_threshold: float = Field(
        default=0.75, ge=0.0, le=1.0, description="Minimum similarity to join a cluster"
    )
    confidence_threshold: float = Field(
        default=0.5, ge=0.0, le=1.0, description="Minimum confidence to include in candidates"
    )
    max_candidates: int = Field(
        default=5, ge=1, description="Maximum candidate clusters per response"
    )
    similarity_algorithm: Literal["cosine", "jaccard", "levenshtein"] = Field(
        default="cosine", description="Algorithm: cosine, jaccard, levenshtein"
    )

    # ─── Quality Enhancement Parameters ─────────────────────────────────────
    identifier_exact_match_boost: float = Field(
        default=0.15, ge=0.0, le=0.5,
        description="Score boost when legal_identifier matches exactly (Q1)"
    )
    identifier_mismatch_penalty: float = Field(
        default=0.20, ge=0.0, le=0.5,
        description="Score penalty when legal_identifiers are both present but different (Q6)"
    )
    representative_update_threshold: float = Field(
        default=0.95, ge=0.0, le=1.0,
        description="Min similarity to consider updating the representative (Q7). "
        "New entity must also have more extracted properties than current representative."
    )
    blocking_enabled: bool = Field(
        default=False,
        description="Enable blocking key pre-filter to reduce comparison space (Q4). "
        "When enabled, only clusters sharing a blocking key with the incoming entity are compared."
    )


class StorageMongoConfig(BaseModel):
    """MongoDB storage backend parameters.

    Configures the connection to a MongoDB instance for persistent entity
    and cluster storage with vector similarity search via Atlas Vector Search.

    Note on Licensing:
        MongoDB 8.x is licensed under SSPL (Server Side Public License).
        The SSPL is not an OSI-approved open-source license. If SSPL is a
        concern for your deployment, consider using FerretDB (Apache 2.0
        licensed) as a drop-in replacement. FerretDB support is on the roadmap.

    Design Rationale:
        MongoDB's flexible document model maps naturally to the entity/cluster
        domain objects without requiring schema migrations. Atlas Vector Search
        enables semantic similarity queries directly within the database layer.
    """

    uri: str = Field(
        default="mongodb://localhost:27018",
        description="MongoDB connection URI (supports authentication, replica sets, etc.)",
    )
    database: str = Field(
        default="entity-resolution-engine-reference",
        description="Database name for ERE collections",
    )
    # Collection names
    entities_collection: str = "entities"
    clusters_collection: str = "clusters"
    # Embedding vector dimension for Atlas Vector Search index definitions.
    # Must match the output dimension of the configured embedding model.
    # Common values: 384 (all-MiniLM-L6-v2), 768 (all-mpnet-base-v2).
    vector_dimension: int = Field(
        default=384,
        description="Dimension of embedding vectors (must match the embedding model output)",
    )


class StoragePostgresConfig(BaseModel):
    """PostgreSQL + pgvector storage backend parameters.

    Configures the connection to a PostgreSQL instance with the pgvector
    extension for efficient approximate nearest neighbor (ANN) vector
    similarity search using HNSW indexes.

    Requirements:
        - PostgreSQL 15+ with the pgvector extension installed
        - HNSW index is created automatically on first use

    Design Rationale:
        PostgreSQL with pgvector provides a single-database solution for both
        relational entity/cluster storage and vector similarity search,
        simplifying deployment compared to a separate vector database.
    """

    host: str = "localhost"
    port: int = 5432
    database: str = "ere_reference"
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
    """Cluster and entity persistence configuration.

    Selects the active storage backend and provides backend-specific
    parameters for MongoDB and PostgreSQL.

    Supported backends:
        - ``"in_memory"``: Fast, no persistence (testing/development)
        - ``"mongodb"``: MongoDB 8.x document store (SSPL licensed)
        - ``"postgres"``: PostgreSQL + pgvector for vector similarity search

    Design Rationale:
        The backend abstraction (Strategy pattern) allows swapping persistence
        without modifying business logic. InMemory enables fast unit testing,
        while MongoDB and PostgreSQL cover different deployment preferences.
    """

    backend: str = "in_memory"  # "in_memory", "mongodb", "postgres"
    mongodb: StorageMongoConfig = Field(default_factory=StorageMongoConfig)
    postgres: StoragePostgresConfig = Field(default_factory=StoragePostgresConfig)


class EmbeddingConfig(BaseModel):
    """Configuration for text embedding generation.

    Controls whether Hugging Face sentence-transformer models are used to
    produce vector embeddings of entity content. When disabled, the service
    falls back to text-based similarity algorithms only.

    Design Rationale:
        Embedding generation is optional because the sentence-transformers
        library has heavy dependencies (PyTorch/ONNX). Disabling embeddings
        by default allows lightweight development setups while still
        supporting semantic similarity in production.
    """

    enabled: bool = Field(default=False, description="Enable Hugging Face embeddings")
    model_name: str = Field(
        default="sentence-transformers/all-MiniLM-L6-v2",
        description="Model name to use for embeddings",
    )
    cache_dir: str = Field(default=".cache/embeddings", description="Local cache path")
    normalize_embeddings: bool = Field(default=True, description="Normalize embedding vectors")
    batch_size: int = Field(default=32, ge=1, description="Batch size for encoding")
    device: str | None = Field(default=None, description="cpu/cuda override")
    max_file_cache_entries: int = Field(default=50000, ge=0, description="Max files in embedding cache directory. 0=unlimited.")


class LoggingConfig(BaseModel):
    """Logging configuration for the ERE service.

    Controls log level, format, and traffic payload logging. Traffic logging
    captures full JSON payloads of incoming requests and outgoing responses,
    which is invaluable for debugging resolution behavior in development.

    Design Rationale:
        Traffic payload logging is enabled by default to aid development
        debugging. The max_content_length truncation prevents log files
        from growing excessively with large entity content.
    """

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
    """Operational limits to protect the service from abuse or overload.

    Defines hard limits on request content size, processing time, and
    concurrency. Requests exceeding these limits are rejected with
    appropriate error responses (ContentTooLargeError or processing timeout).

    Design Rationale:
        Explicit limits prevent unbounded resource consumption from malformed
        or oversized requests, maintaining predictable behavior during
        evaluation runs.
    """

    max_content_size: int = Field(default=1048576, description="Max content size in bytes")
    processing_timeout: int = Field(default=25, description="Processing timeout in seconds")
    workers: int = Field(
        default=1,
        ge=1,
        le=32,
        description="Number of concurrent worker threads for request processing. "
        "Set to 1 for sequential processing, or higher for parallel throughput.",
    )


class PropertyDefinition(BaseModel):
    """A single extractable property for an entity type.

    Defines how to locate, weight, and preprocess one property from RDF/TTL
    content. Multiple PropertyDefinitions are grouped per entity type in
    the PropertyExtractionConfig.

    Fields:
        name: Human-readable property identifier (must be unique within
            an entity type's property list).
        xpath: XPath-like selector to locate the property in parsed RDF.
            Uses simplified path notation (e.g., "org:Organization/org:legalName").
        weight: Numeric weight controlling this property's contribution
            to the final Composite_Vector. Higher = more influence.
        filters: One or more text preprocessing filters applied in sequence
            before embedding. Can be a single filter string or a list.
            Filters are applied in the order specified.
    """

    name: str = Field(
        ...,
        min_length=1,
        max_length=128,
        description="Human-readable property name (unique within entity type)",
    )
    xpath: str = Field(
        ...,
        min_length=1,
        max_length=512,
        description="XPath/selector to locate property in RDF",
    )
    weight: float = Field(
        ...,
        ge=0.0,
        le=10.0,
        description="Weight for embedding combination (0 = extract-only, no embedding; 0 < weight <= 10)",
    )
    filters: list[Literal[
        "uppercase", "lowercase", "trim", "remove_special_characters",
        "strip_company_suffixes", "strip_telephone_chars", "numeric",
        "strip_dots", "strip_spaces", "alphanumeric", "last_part_of_url"
    ]] = Field(
        ...,
        min_length=1,
        description="Preprocessing filter(s) to apply in sequence before embedding",
        alias="filter",
    )

    model_config = {"populate_by_name": True}

    @model_validator(mode="before")
    @classmethod
    def _normalize_filter_to_list(cls, data: dict) -> dict:
        """Accept both a single filter string and a list of filters.

        YAML examples:
            filter: "lowercase"                → filters: ["lowercase"]
            filter: ["trim", "lowercase"]      → filters: ["trim", "lowercase"]
        """
        if isinstance(data, dict):
            # Handle both 'filter' and 'filters' keys
            val = data.get("filter") or data.get("filters")
            if isinstance(val, str):
                data["filter"] = [val]
            elif isinstance(val, list):
                data["filter"] = val
        return data


class PropertyExtractionConfig(BaseModel):
    """Property extraction configuration per entity type.

    Maps entity type URIs to lists of PropertyDefinitions that describe
    which properties to extract from RDF/TTL content for that entity type.

    When an entity type has no entry here, the system falls back to the
    existing full-content embedding behavior.

    Validation:
        - Rejects duplicate property names within the same entity type.

    YAML format (direct mapping under property_extraction key):
        property_extraction:
          "http://www.w3.org/ns/org#Organization":
            - name: "legal_name"
              xpath: "org:Organization/org:legalName"
              weight: 2.0
              filter: "lowercase"
    """

    entity_types: dict[str, list[PropertyDefinition]] = Field(
        default_factory=dict,
        description="Mapping from entity type URI to list of property definitions",
    )

    @model_validator(mode="before")
    @classmethod
    def _accept_direct_mapping(cls, data: dict) -> dict:
        """Accept the YAML format where entity type URIs are direct keys.

        If the input dict does not contain an 'entity_types' key, treat the
        entire dict as the entity_types mapping (direct YAML format).
        """
        if isinstance(data, dict) and "entity_types" not in data:
            return {"entity_types": data}
        return data

    @model_validator(mode="after")
    def _check_no_duplicate_property_names(self) -> "PropertyExtractionConfig":
        """Reject configurations with duplicate property names per entity type."""
        for entity_type, properties in self.entity_types.items():
            seen_names: set[str] = set()
            for idx, prop in enumerate(properties):
                if prop.name in seen_names:
                    raise ValueError(
                        f"Duplicate property name '{prop.name}' in entity type "
                        f"'{entity_type}' at property index {idx}"
                    )
                seen_names.add(prop.name)
        return self


class EREConfig(BaseModel):
    """Root configuration model for the Entity Resolution Engine.

    Aggregates all configuration sections into a single validated object.
    All sections are optional and fall back to sensible defaults, allowing
    minimal configuration files for simple deployments.

    Design Rationale:
        A single root model ensures configuration is validated holistically
        at startup rather than failing at runtime when a specific section is
        first accessed. This follows the **Fail Fast** principle.

    Example:
        >>> from ere.config import load_config
        >>> config = load_config("config/ere_config.yaml")
        >>> config.clustering.similarity_threshold
        0.75
        >>> config.storage.backend
        'in_memory'
    """

    service: ServiceConfig = Field(default_factory=ServiceConfig)
    messaging: MessagingConfig = Field(default_factory=MessagingConfig)
    clustering: ClusteringConfig = Field(default_factory=ClusteringConfig)
    storage: StorageConfig = Field(default_factory=StorageConfig)
    embedding: EmbeddingConfig = Field(default_factory=EmbeddingConfig)
    logging: LoggingConfig = Field(default_factory=LoggingConfig)
    limits: LimitsConfig = Field(default_factory=LimitsConfig)
    property_extraction: PropertyExtractionConfig = Field(
        default_factory=PropertyExtractionConfig
    )


# ─── Loading ─────────────────────────────────────────────────────────────────

# Matches ${VAR} and ${VAR:-default} placeholders anywhere in the raw YAML text.
_ENV_VAR_PATTERN = re.compile(r"\$\{(?P<name>[A-Za-z_][A-Za-z0-9_]*)(:-(?P<default>[^}]*))?\}")


def _expand_env_vars(text: str) -> str:
    """Expand ``${VAR}`` / ``${VAR:-default}`` placeholders in raw YAML text.

    Substitution happens line-by-line before YAML parsing, so placeholders
    may appear anywhere a scalar value is expected (strings, numbers, etc.).
    Full-line comments (lines whose first non-whitespace character is ``#``)
    are left untouched, so documentation examples such as
    ``# Use ${VAR_NAME} to override`` do not get expanded or raise errors.

    Raises:
        ValueError: If a placeholder has no matching environment variable and
            no default was supplied.
    """

    def _replace(match: re.Match[str]) -> str:
        name = match.group("name")
        default = match.group("default")
        value = os.environ.get(name)
        if value is not None:
            return value
        if default is not None:
            return default
        raise ValueError(
            f"Config references environment variable '{name}' which is not set "
            f"and has no default (use ${{{name}:-default}} to supply one)"
        )

    lines = [
        line if line.lstrip().startswith("#") else _ENV_VAR_PATTERN.sub(_replace, line)
        for line in text.splitlines(keepends=True)
    ]
    return "".join(lines)


def load_config(path: Optional[str | Path] = None) -> EREConfig:
    """Load ERE configuration from a YAML file with environment variable overrides.

    Reads the specified YAML file, expands any ``${VAR}`` / ``${VAR:-default}``
    placeholders using the environment (loading a `.env` file first, which
    takes precedence over already-set shell variables), validates all values
    via Pydantic, and then applies the legacy ``ERE_*`` overrides for
    deployment flexibility. If no path is provided, returns a fully-defaulted
    configuration.

    Args:
        path: Path to the YAML config file. If None, returns default config.
            Accepts both string paths and pathlib.Path objects.

    Returns:
        A fully validated EREConfig instance with all sections populated.

    Raises:
        FileNotFoundError: If the specified config file does not exist.
        ValueError: If the YAML references an unset environment variable
            without a default.
        yaml.YAMLError: If the file contains invalid YAML syntax.
        pydantic.ValidationError: If values fail validation constraints
            (e.g., similarity_threshold outside [0, 1]).

    Example:
        >>> config = load_config("config/ere_config.yaml")
        >>> config.service.name
        'entity-resolution-engine'

        >>> config = load_config()  # All defaults
        >>> config.messaging.backend
        'in_memory'
    """
    if path is None:
        return EREConfig()

    config_path = Path(path)
    if not config_path.exists():
        raise FileNotFoundError(f"Configuration file not found: {config_path}")

    # Load `.env` into the process environment before resolving placeholders.
    # Search starts at the current working directory (like Docker Compose),
    # not the location of this source file. override=True so `.env` values
    # win over same-named variables already exported in the shell.
    load_dotenv(find_dotenv(usecwd=True), override=True)

    with open(config_path) as f:
        raw_text = f.read()

    raw = yaml.safe_load(_expand_env_vars(raw_text)) or {}

    config = EREConfig.model_validate(raw)

    # ── Environment variable overrides ──────────────────────────────────────
    # Allow container/runtime overrides for Redis and MongoDB connectivity
    # without requiring a separate YAML file for every deployment target.
    # This is a common pattern in containerized services where connection
    # details are injected via environment (e.g., Docker Compose, Kubernetes).

    redis_host = os.getenv("REDIS_HOST")
    if redis_host:
        config.messaging.redis.host = redis_host

    redis_port = os.getenv("REDIS_PORT")
    if redis_port:
        config.messaging.redis.port = int(redis_port)

    redis_db = os.getenv("REDIS_DB")
    if redis_db:
        config.messaging.redis.db = int(redis_db)

    redis_password = os.getenv("REDIS_PASSWORD")
    if redis_password:
        config.messaging.redis.password = redis_password

    mongodb_uri = os.getenv("MONGODB_URI")
    if mongodb_uri:
        config.storage.mongodb.uri = mongodb_uri

    mongodb_database = os.getenv("MONGODB_DATABASE")
    if mongodb_database:
        config.storage.mongodb.database = mongodb_database

    return config
