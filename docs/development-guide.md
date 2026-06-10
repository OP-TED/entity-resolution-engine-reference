# Development Guide

Comprehensive guide for setting up, developing, testing, and deploying the ERE Prototype Template.

For architecture overview, see [architecture.md](architecture.md). For API flows, see [sequence-diagrams.md](sequence-diagrams.md).

---

## Prerequisites

| Tool | Version | Purpose |
|------|---------|---------|
| Python | 3.12+ | Runtime |
| Poetry | 1.7+ | Dependency management |
| Docker | 24+ | Container runtime |
| Docker Compose | 2.20+ | Multi-service orchestration |
| Redis | 7.x | Messaging transport (or Docker) |
| Make | any | Build automation |

---

## Quick Start

```bash
# Clone and enter the project
git clone <repository-url>
cd ere-prototype-template

# Install dependencies (ERE service)
make install

# Install client dependencies
cd ere-client && make install && cd ..

# Run tests (no external services needed)
make test

# Start with Docker (Redis + ERE)
make docker-up
```

---

## Dependency Management

### ERE Service (root `pyproject.toml`)

```bash
# Install base dependencies
poetry install

# Install with MongoDB support
poetry install --extras mongodb

# Install with PostgreSQL support
poetry install --extras postgres

# Install with embeddings support (large download: PyTorch/ONNX)
poetry install --extras embeddings

# Install everything
poetry install --all-extras
```

### ERE Client (`ere-client/pyproject.toml`)

```bash
cd ere-client
poetry install
```

The client has minimal dependencies: `click`, `redis`, `rich`, `pydantic`, `PyYAML`.

---

## Configuration

### ERE Service Configuration

Configuration is loaded from YAML with environment variable overrides:

```yaml
# config/ere_config.yaml
service:
  name: ere-prototype
  version: "0.1.0"
  supported_entity_types:
    - "http://www.w3.org/ns/org#Organization"

messaging:
  backend: redis          # "in_memory" or "redis"
  redis:
    host: localhost
    port: 6379
    request_channel: "ere:requests"
    response_channel: "ere:responses"

storage:
  backend: in_memory      # "in_memory", "mongodb", or "postgres"

clustering:
  similarity_algorithm: cosine   # "cosine", "jaccard", or "levenshtein"
  similarity_threshold: 0.75
  confidence_threshold: 0.5
  max_candidates: 5

embedding:
  enabled: false
  model_name: "sentence-transformers/all-MiniLM-L6-v2"

logging:
  level: INFO
  traffic_log_payloads: true
```

### Environment Variable Overrides

| Variable | Overrides | Example |
|----------|-----------|---------|
| `ERE_CONFIG` | Config file path | `config/ere_config_docker.yaml` |
| `ERE_REDIS_HOST` | `messaging.redis.host` | `redis` |
| `ERE_REDIS_PORT` | `messaging.redis.port` | `6379` |
| `ERE_REDIS_DB` | `messaging.redis.db` | `0` |
| `ERE_REDIS_PASSWORD` | `messaging.redis.password` | `secretpass` |
| `ERE_MONGODB_URI` | `storage.mongodb.uri` | `mongodb://mongo:27017` |
| `ERE_MONGODB_DATABASE` | `storage.mongodb.database` | `ere_prod` |

### Client Configuration

```yaml
# ere-client/config/client_config.yaml
redis:
  host: localhost
  port: 6379
  request_channel: "ere:requests"
  response_channel: "ere:responses"

defaults:
  source_id: "ere-client"
  entity_type: "http://www.w3.org/ns/org#Organization"
  content_type: "text/turtle"

response:
  timeout: 30
  poll_interval: 1
```

---

## Storage Backend Configuration

### InMemory (Default)

No configuration needed. Data is lost on restart. Best for:
- Unit and integration testing
- Quick experimentation
- Development without Docker

### MongoDB

```yaml
storage:
  backend: mongodb
  mongodb:
    uri: "mongodb://localhost:27017"
    database: "ere_prototype"
    entities_collection: "entities"
    clusters_collection: "clusters"
    vector_dimension: 384
```

Requirements:
- MongoDB 8.x running (or Docker: `make docker-up-mongodb`)
- `pymongo` installed (`poetry install --extras mongodb`)
- For vector search: MongoDB Atlas or self-managed with Atlas Search (mongot)

### PostgreSQL + pgvector

```yaml
storage:
  backend: postgres
  postgres:
    host: localhost
    port: 5432
    database: ere_prototype
    user: ere
    password: ""
    vector_dimension: 384
```

Requirements:
- PostgreSQL 15+ with pgvector extension
- Docker: `make docker-up-postgres`
- `psycopg[binary]` installed (`poetry install --extras postgres`)

---

## Testing Workflows

### Unit Tests

```bash
make test              # Run all unit tests
make test-verbose      # Verbose output with test names
make coverage          # Run with coverage report
```

Unit tests use InMemory backends — no external services required.

### BDD Tests

```bash
make test-bdd          # Run Behave BDD scenarios
```

BDD tests describe resolution behaviour in Gherkin syntax.

### Docker-based Tests

```bash
make test-docker       # Run tests against Docker services
```

Starts Docker Compose services, runs integration tests, then stops services.

### All Tests

```bash
make test-all          # Unit + BDD + Docker tests
```

### Code Quality

```bash
make lint              # Run ruff linter
make format            # Auto-format with ruff
make lint-fix          # Auto-fix linting issues
```

---

## Docker Deployment Patterns

### Start Specific Profiles

```bash
# Redis only (messaging)
docker compose --profile redis up -d

# Redis + MongoDB
docker compose --profile redis --profile mongodb up -d

# Redis + PostgreSQL
docker compose --profile redis --profile postgres up -d

# Full stack with monitoring
docker compose --profile redis --profile mongodb --profile postgres --profile redis-insight up -d
```

### Using Makefile Shortcuts

```bash
make docker-up              # Core + Redis (default)
make docker-up-mongodb      # Core + Redis + MongoDB + Mongo Express
make docker-up-postgres     # Core + Redis + PostgreSQL + pgAdmin
make docker-down            # Stop all services
make docker-logs            # Follow service logs
make docker-build           # Rebuild ERE service image
```

### Accessing Admin UIs

| UI | URL | Credentials |
|----|-----|-------------|
| Mongo Express | http://localhost:8081 | (none) |
| pgAdmin | http://localhost:5050 | admin@admin.com / admin |
| Redis Insight | http://localhost:5540 | (none) |

---

## Running the ERE Service

### Local (Poetry)

```bash
# With defaults (InMemory storage, InMemory messaging)
python -m ere.main

# With specific config
python -m ere.main --config config/ere_config.yaml

# With Docker Redis
ERE_REDIS_HOST=localhost python -m ere.main --config config/ere_config.yaml
```

### Docker

```bash
make docker-up      # Starts ERE + Redis
make docker-logs    # View logs
```

### Using the Client

```bash
cd ere-client

# Send a resolution request
poetry run ere-client resolve "ACME Corporation, London, UK"

# Send from a JSON file
poetry run ere-client send-file samples/sample_request.json

# Monitor responses
poetry run ere-client listen

# Check connection status
poetry run ere-client status
```

---

## Troubleshooting

### Redis Connection Refused

```
redis.exceptions.ConnectionError: Error connecting to localhost:6379
```

**Solution**: Start Redis via Docker (`make docker-up`) or install Redis locally.

### MongoDB Connection Failed

```
pymongo.errors.ServerSelectionTimeoutError: localhost:27017
```

**Solution**: Start MongoDB (`make docker-up-mongodb`) and verify port 27017 is accessible.

### pgvector Extension Not Found

```
psycopg.errors.UndefinedFile: could not open extension control file "vector"
```

**Solution**: Use the `pgvector/pgvector:pg15` Docker image which includes the extension pre-installed.

### sentence-transformers Import Error

```
ImportError: No module named 'sentence_transformers'
```

**Solution**: Install the embeddings extra: `poetry install --extras embeddings`. Note: this downloads ~2GB of PyTorch dependencies.

### Embedding Dimension Mismatch

```
ValueError: Embedding dimension 768 doesn't match configured dimension 384
```

**Solution**: Ensure `embedding.model_name` in config matches the `vector_dimension` in storage config. The default model (`all-MiniLM-L6-v2`) produces 384-dimensional vectors.

### BLPOP Timeout (No Response)

```
⏱ No response received within timeout.
```

**Solution**: Verify the ERE service is running and consuming from the same Redis channel. Check `ere-client status` to confirm connectivity and queue lengths.
