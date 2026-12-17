"""
Unit Tests — Configuration Module
==================================

Tests YAML loading, validation, and default fallback behaviour.
"""

import pytest

from ere.config import EREConfig, load_config


pytestmark = pytest.mark.unit


class TestLoadConfig:
    """Tests for the load_config function."""

    def test_load_default_config_when_no_path(self):
        """Loading with None returns a valid default configuration."""
        config = load_config(None)
        assert isinstance(config, EREConfig)
        assert config.service.name == "entity-resolution-engine"
        assert config.clustering.similarity_threshold == 0.75

    def test_load_config_from_yaml(self, tmp_path):
        """Loading from a valid YAML file populates all sections."""
        config_file = tmp_path / "test_config.yaml"
        config_file.write_text("""
service:
  name: "test-ere"
  version: "0.2.0"
  supported_entity_types:
    - "http://example.org/TestType"
clustering:
  similarity_threshold: 0.85
  max_candidates: 3
""")
        config = load_config(config_file)
        assert config.service.name == "test-ere"
        assert config.service.version == "0.2.0"
        assert config.clustering.similarity_threshold == 0.85
        assert config.clustering.max_candidates == 3

    def test_load_config_file_not_found(self):
        """Loading from a non-existent path raises FileNotFoundError."""
        with pytest.raises(FileNotFoundError):
            load_config("/nonexistent/path/config.yaml")

    def test_load_config_partial_yaml(self, tmp_path):
        """Partial YAML uses defaults for missing sections."""
        config_file = tmp_path / "partial.yaml"
        config_file.write_text("service:\n  name: partial-test\n")
        config = load_config(config_file)
        assert config.service.name == "partial-test"
        # Defaults for other sections
        assert config.clustering.similarity_threshold == 0.75
        assert config.messaging.backend == "in_memory"

    def test_validation_rejects_invalid_threshold(self, tmp_path):
        """Threshold values outside [0, 1] are rejected."""
        config_file = tmp_path / "invalid.yaml"
        config_file.write_text("clustering:\n  similarity_threshold: 1.5\n")
        with pytest.raises(Exception):  # pydantic.ValidationError
            load_config(config_file)


class TestDockerConfig:
    """Tests for the Docker-specific runtime configuration."""

    def test_docker_config_uses_redis_service_name(self):
        """Docker config should point at the Redis service name used by Compose."""
        config = load_config("config/ere_config_docker.yaml")

        assert config.messaging.backend == "redis"
        assert config.messaging.redis.host == "ersys-redis"
        assert config.messaging.redis.port == 6379

    def test_redis_password_override_is_loaded_from_environment(self, monkeypatch):
        """Redis password should be taken from the runtime environment override."""
        monkeypatch.setenv("ERE_REDIS_PASSWORD", "secret-pass")

        config = load_config("config/ere_config_docker.yaml")

        assert config.messaging.redis.password == "secret-pass"

    def test_mongodb_uri_override_is_loaded_from_environment(self, monkeypatch):
        """MongoDB URI should support runtime overrides for containerized deployments."""
        monkeypatch.setenv("ERE_MONGODB_URI", "mongodb://mongo-host:27017")

        config = load_config("config/ere_config_docker.yaml")

        assert config.storage.mongodb.uri == "mongodb://mongo-host:27017"


class TestEnvVarSubstitution:
    """Tests for ${VAR} / ${VAR:-default} placeholder expansion in YAML config."""

    def test_placeholder_resolved_from_environment(self, tmp_path, monkeypatch):
        """A ${VAR} placeholder is replaced with the environment variable's value."""
        monkeypatch.setenv("TEST_REDIS_PASSWORD", "from-env")
        config_file = tmp_path / "config.yaml"
        config_file.write_text(
            'messaging:\n  redis:\n    password: "${TEST_REDIS_PASSWORD}"\n'
        )
        config = load_config(config_file)
        assert config.messaging.redis.password == "from-env"

    def test_placeholder_falls_back_to_default(self, tmp_path, monkeypatch):
        """A ${VAR:-default} placeholder uses the default when VAR is unset."""
        monkeypatch.delenv("TEST_UNSET_VAR", raising=False)
        config_file = tmp_path / "config.yaml"
        config_file.write_text(
            'messaging:\n  redis:\n    host: "${TEST_UNSET_VAR:-fallback-host}"\n'
        )
        config = load_config(config_file)
        assert config.messaging.redis.host == "fallback-host"

    def test_placeholder_without_default_raises_when_unset(self, tmp_path, monkeypatch):
        """A ${VAR} placeholder with no default raises if VAR is unset."""
        monkeypatch.delenv("TEST_UNSET_VAR", raising=False)
        config_file = tmp_path / "config.yaml"
        config_file.write_text(
            'messaging:\n  redis:\n    host: "${TEST_UNSET_VAR}"\n'
        )
        with pytest.raises(ValueError, match="TEST_UNSET_VAR"):
            load_config(config_file)

    def test_placeholder_in_comment_line_is_ignored(self, tmp_path):
        """A ${VAR} example inside a full-line comment is not expanded or validated."""
        config_file = tmp_path / "config.yaml"
        config_file.write_text(
            "# Example: host: \"${UNSET_DOC_VAR}\"\n"
            'service:\n  name: "comment-test"\n'
        )
        config = load_config(config_file)
        assert config.service.name == "comment-test"

    def test_dotenv_file_overrides_existing_shell_variable(self, tmp_path, monkeypatch):
        """A .env file in the working directory takes precedence over the shell env."""
        monkeypatch.setenv("TEST_DOTENV_VAR", "from-shell")
        (tmp_path / ".env").write_text("TEST_DOTENV_VAR=from-dotenv\n")
        config_file = tmp_path / "config.yaml"
        config_file.write_text(
            'messaging:\n  redis:\n    host: "${TEST_DOTENV_VAR}"\n'
        )
        monkeypatch.chdir(tmp_path)
        config = load_config(config_file)
        assert config.messaging.redis.host == "from-dotenv"


class TestStorageConfig:
    """Tests for storage backend configuration models."""

    def test_default_storage_is_in_memory(self):
        """Default storage backend is in_memory."""
        config = load_config(None)
        assert config.storage.backend == "in_memory"

    def test_mongodb_config_from_yaml(self, tmp_path):
        """MongoDB configuration is correctly parsed from YAML."""
        config_file = tmp_path / "mongo.yaml"
        config_file.write_text("""
storage:
  backend: "mongodb"
  mongodb:
    uri: "mongodb://user:pass@host:27017"
    database: "test_db"
    entities_collection: "my_entities"
    clusters_collection: "my_clusters"
""")
        config = load_config(config_file)
        assert config.storage.backend == "mongodb"
        assert config.storage.mongodb.uri == "mongodb://user:pass@host:27017"
        assert config.storage.mongodb.database == "test_db"
        assert config.storage.mongodb.entities_collection == "my_entities"
        assert config.storage.mongodb.clusters_collection == "my_clusters"

    def test_postgres_config_from_yaml(self, tmp_path):
        """PostgreSQL configuration is correctly parsed from YAML."""
        config_file = tmp_path / "postgres.yaml"
        config_file.write_text("""
storage:
  backend: "postgres"
  postgres:
    host: "db.example.com"
    port: 5433
    database: "ere_prod"
    user: "admin"
    password: "secret"
    vector_dimension: 768
    db_schema: "ere_schema"
""")
        config = load_config(config_file)
        assert config.storage.backend == "postgres"
        assert config.storage.postgres.host == "db.example.com"
        assert config.storage.postgres.port == 5433
        assert config.storage.postgres.database == "ere_prod"
        assert config.storage.postgres.user == "admin"
        assert config.storage.postgres.password == "secret"
        assert config.storage.postgres.vector_dimension == 768
        assert config.storage.postgres.db_schema == "ere_schema"

    def test_mongodb_config_defaults(self):
        """MongoDB config has sensible defaults."""
        config = load_config(None)
        assert config.storage.mongodb.uri == "mongodb://localhost:27018"
        assert config.storage.mongodb.database == "entity-resolution-engine-reference"
        assert config.storage.mongodb.entities_collection == "entities"
        assert config.storage.mongodb.clusters_collection == "clusters"

    def test_postgres_config_defaults(self):
        """PostgreSQL config has sensible defaults."""
        config = load_config(None)
        assert config.storage.postgres.host == "localhost"
        assert config.storage.postgres.port == 5432
        assert config.storage.postgres.vector_dimension == 384
        assert config.storage.postgres.db_schema == "public"
