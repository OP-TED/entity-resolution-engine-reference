# ERE Prototype Template

A modular, configurable Entity Resolution Engine (ERE) prototype that implements the ERS–ERE contract defined in [entity-resolution-spec](../../entity-resolution-spec/).

This template provides a working skeleton for building conformant ERE implementations, complete with BDD test cases, pluggable storage backends (MongoDB, PostgreSQL+pgvector), YAML-based configuration, Docker deployment, and structured traffic logging for use as an ERS testing platform.

## Architecture

The ERE Service is composed of loosely-coupled components, each with a single responsibility:

```mermaid
graph TB
    subgraph ERE Service
        Main[main.py<br/>Entry Point]
        Config[config.py<br/>YAML Config]
        Service[service.py<br/>Orchestrator]
        Engine[engine.py<br/>Resolution Logic]
        Messaging[messaging.py<br/>Transport Layer]
        Storage[storage.py<br/>Persistence Interface]
        Embedder[embedder.py<br/>Text Embeddings]
        Traffic[traffic.py<br/>Traffic Logger]
        Models[models.py<br/>Pydantic Models]
    end

    subgraph Storage Backends
        InMemory[InMemoryStorage]
        MongoDB[MongoDBStorage]
        Postgres[PostgresStorage + pgvector]
    end

    subgraph Messaging Backends
        InMemBroker[InMemoryBroker]
        RedisBroker[RedisBroker]
    end

    Main --> Config
    Main --> Service
    Service --> Engine
    Service --> Messaging
    Service --> Traffic
    Engine --> Storage
    Engine --> Embedder
    Storage --> InMemory
    Storage --> MongoDB
    Storage --> Postgres
    Messaging --> InMemBroker
    Messaging --> RedisBroker
```

### Resolution Request Flow

The primary message flow shows an end-to-end resolution from client through the service:

```mermaid
sequenceDiagram
    participant Client as ERE Client (CLI)
    participant Redis as Redis Broker
    participant Service as EREService
    participant Engine as ResolutionEngine
    participant Storage as StorageBackend
    participant Embedder as HuggingFaceEmbedder

    Client->>Redis: RPUSH ere_requests (JSON)
    Redis-->>Service: BLPOP ere_requests
    Service->>Service: _validate_request()
    Service->>Engine: resolve(entity_mention, proposed, excluded)
    Engine->>Embedder: embed(content)
    Embedder-->>Engine: vector[384]
    Engine->>Storage: get_all_clusters(entity_type)
    Storage-->>Engine: existing_clusters[]
    loop For each cluster
        Engine->>Engine: compute_similarity(content, representative)
    end
    alt similarity >= threshold
        Engine->>Storage: store_entity + add_entity_to_cluster
    else new singleton
        Engine->>Storage: store_entity + create_cluster
    end
    Engine-->>Service: ResolutionResult(candidates)
    Service->>Redis: RPUSH ere_responses (JSON)
    Redis-->>Client: BLPOP ere_responses
```

> For the full set of diagrams (error handling, CLI interactions, storage operations, messaging layer), see [docs/sequence-diagrams.md](docs/sequence-diagrams.md).

```
┌──────────────────────────────────────────────────────────────────────────────┐
│                             ERE Service                                      │
├──────────┬──────────────┬──────────────┬─────────────────┬───────────────────┤
│  Config  │   Messaging  │    Engine    │     Storage     │  Traffic Logger   │
│  (YAML)  │   (Broker)   │ (Resolution) │  (Persistence)  │ (Console/Debug)   │
├──────────┼──────────────┼──────────────┼─────────────────┼───────────────────┤
│ere_config│ • InMemory   │ • Cosine     │ • InMemory      │ • Colour-coded    │
│  .yaml   │ • Redis      │ • Jaccard    │ • MongoDB 8.x   │ • Payload dump    │
│          │              │ • Levenshtein│ • PostgreSQL +  │ • Timing info     │
│          │              │              │   pgvector      │                   │
└──────────┴──────────────┴──────────────┴─────────────────┴───────────────────┘
```

## Documentation

Detailed documentation is available in the [`docs/`](docs/) folder:

| Document | Contents |
|----------|----------|
| [Architecture](docs/architecture.md) | Component diagram, deployment topology, data flow |
| [Sequence Diagrams](docs/sequence-diagrams.md) | All runtime message flow diagrams (6 diagrams) |
| [Class Diagrams](docs/class-diagrams.md) | UML class hierarchies for both packages |
| [Development Guide](docs/development-guide.md) | Setup, testing, storage config, Docker patterns, troubleshooting |

## Modules

| Module | Purpose |
|--------|---------|
| `ere/config.py` | YAML configuration loading and validation via Pydantic |
| `ere/models.py` | Pydantic data models implementing the ERS–ERE message contract |
| `ere/engine.py` | Core resolution/clustering logic with pluggable similarity algorithms |
| `ere/messaging.py` | Transport layer (InMemory for testing, Redis for production) |
| `ere/storage.py` | Storage interface, in-memory backend, and factory |
| `ere/storage_mongodb.py` | MongoDB persistent storage backend with vector search |
| `ere/storage_postgres.py` | PostgreSQL + pgvector persistent storage backend |
| `ere/property_extraction.py` | Weighted property extraction pipeline for RDF/TTL content |
| `ere/preprocessing.py` | Text normalization filters (uppercase, strip suffixes, etc.) |
| `ere/rdf_parser.py` | RDF/Turtle parser for extracting properties via XPath selectors |
| `ere/embedder.py` | HuggingFace sentence-transformers embedding generation |
| `ere/service.py` | Top-level orchestration: validation, resolution, response publishing |
| `ere/traffic.py` | Structured, colour-coded traffic logging for all incoming/outgoing messages |
| `ere/main.py` | Entry point: consumer loop with startup banner and graceful shutdown |

## Requirements

- Python 3.12+
- [Poetry](https://python-poetry.org/) for dependency management
- Make (for convenience targets)
- Docker & Docker Compose (for containerized deployment)
- Redis (optional — for messaging backend)
- MongoDB 8.x or FerretDB (optional — for MongoDB storage backend)
- PostgreSQL 15+ with pgvector (optional — for vector similarity storage)

## Quick Start

### Local Development (no Docker)

```bash
# Install core dependencies
make install

# Install with MongoDB storage support
poetry install --extras mongodb

# Install with PostgreSQL storage support
poetry install --extras postgres

# Install all storage backends
poetry install --extras all-storage

# Run all tests (unit + BDD)
make test

# Start the service with in-memory backends (no Redis needed)
make run
```

### Docker Deployment

```bash
# Build the Docker image
make docker-build

# Start ERE only (in-memory backends)
make docker-up

# Start ERE + Redis
make docker-up-redis

# Start ERE + MongoDB + Vector Search + Mongo Express
make docker-up-mongodb

# Start ERE + PostgreSQL (pgvector)
make docker-up-postgres

# Start all services (full stack)
make docker-up-full

# View logs
make docker-logs

# Stop everything
make docker-down
```

### MongoDB with Vector Search (first-time setup)

The MongoDB profile uses MongoDB Community Server 8.2 with a `mongot` sidecar for native `$vectorSearch` support. Before first use:

```bash
# Generate keyfile and mongot password (one-time)
bash config/mongodb/generate-secrets.sh

# Start the MongoDB profile
docker compose --profile mongodb up -d
```

The stack will:
1. Start MongoDB 8.2 as a single-node replica set
2. Run an init container to create the replica set + users (admin, mongotUser, ere)
3. Start the mongot sidecar (connects to mongod, syncs data for vector search)
4. Start the ERE service and Mongo Express GUI

## Docker Deployment

### Profiles

The `docker-compose.yml` uses Docker Compose profiles to make Redis and Redis Insight optional:

| Profile | Services Started | Use Case |
|---------|-----------------|----------|
| _(none)_ | ERE only | In-memory testing, no external deps |
| `redis` | ERE + Redis | Production-like messaging |
| `redis-insight` | ERE + Redis + Redis Insight | Development with Redis GUI |
| `mongodb` | ERE + MongoDB + mongot + init + Mongo Express | MongoDB storage with vector search |
| `postgres` | ERE + PostgreSQL + pgAdmin | pgvector storage with GUI |
| `full` | All services | Full development/testing stack |

### Usage Examples

```bash
# ERE with in-memory backends (default)
docker compose up -d ere

# ERE + Redis (messaging via Redis queues)
docker compose --profile redis up -d

# Full stack with Redis Insight GUI
docker compose --profile full up -d

# Using the override file (activates all services without profiles)
docker compose -f docker-compose.yml -f docker-compose.redis.yml up -d
```

### Connecting to an External Redis

If your ERS already runs a Redis instance (e.g., `ersys-redis` on the `ersys-local` network), you don't need the containerized one. Simply:

1. Edit `config/ere_config_docker.yaml`:
   ```yaml
   messaging:
     backend: "redis"
     redis:
       host: "ersys-redis"
       port: 6379
       db: 0
       request_channel: "ere_requests"
       response_channel: "ere_responses"
   ```

2. Start only the ERE container:
   ```bash
   docker compose up -d ere
   ```

Or override via environment variable:
```bash
ERE_REDIS_HOST=ersys-redis docker compose up -d ere
```

### Ports

| Service | Default Port | Environment Variable |
|---------|-------------|---------------------|
| Redis | 6379 | `REDIS_PORT` |
| Redis Insight | 5540 | `REDISINSIGHT_PORT` |
| MongoDB | 27017 | `MONGODB_PORT` |
| mongot health | 28080 | `MONGOT_HEALTH_PORT` |
| mongot metrics | 29946 | `MONGOT_METRICS_PORT` |
| Mongo Express | 8081 | `MONGO_EXPRESS_PORT` |
| PostgreSQL | 5432 | `POSTGRES_PORT` |
| pgAdmin | 5050 | `PGADMIN_PORT` |

### Redis Insight

When running with the `redis-insight` or `full` profile, Redis Insight is available at `http://localhost:5540`. On first access, add a connection to:
- Host: `redis` (Docker network) or `localhost` (if accessing from host)
- Port: `6379`

This lets you inspect the request/response queues (`ere_requests`, `ere_responses`) in real time.

### Mongo Express

When running with the `mongodb` or `full` profile, Mongo Express is available at `http://localhost:8081`. Default credentials:
- Username: `admin` (override with `MONGO_EXPRESS_USER`)
- Password: `admin` (override with `MONGO_EXPRESS_PASSWORD`)

This lets you browse the `ere_prototype` database, inspect entity and cluster documents, and run ad-hoc queries during development.

### pgAdmin

When running with the `postgres` or `full` profile, pgAdmin is available at `http://localhost:5050`. Default credentials:
- Email: `admin@ere.local` (override with `PGADMIN_EMAIL`)
- Password: `admin` (override with `PGADMIN_PASSWORD`)

On first access, add a server connection:
- Host: `postgres` (Docker service name)
- Port: `5432`
- Database: `ere_prototype`
- Username: `ere`
- Password: `ere_dev_password`

This lets you browse ERE tables (`entities`, `clusters`), inspect pgvector embeddings, and run SQL queries.

### Volumes

| Volume | Purpose |
|--------|---------|
| `redis-data` | Redis persistence (AOF) |
| `redisinsight-data` | Redis Insight configuration |
| `mongodb-data` | MongoDB document storage |
| `mongot-data` | mongot vector search index data |
| `postgres-data` | PostgreSQL data directory |
| `pgadmin-data` | pgAdmin configuration and saved servers |

To reset all data:
```bash
make docker-down-volumes
```

## Storage Backends

The ERE supports pluggable persistent storage. Select the backend via `storage.backend` in the config file.

### In-Memory (default)

No external dependencies. Fast but all data is lost on restart. Ideal for testing and development.

```yaml
storage:
  backend: "in_memory"
```

### MongoDB

Document-based storage using MongoDB Community Server 8.2+ with native `$vectorSearch` via the `mongot` sidecar process. Stores entities and clusters as JSON documents with vector search indexes for efficient approximate nearest-neighbor similarity queries at scale.

```yaml
storage:
  backend: "mongodb"
  mongodb:
    uri: "mongodb://ere:ere_dev_password@mongodb:27017/ere_prototype?authSource=admin&directConnection=true"
    database: "ere_prototype"
```

Install the driver: `poetry install --extras mongodb`

Docker: `docker compose --profile mongodb up -d`

**Setup:** Requires a one-time secret generation step — see [MongoDB with Vector Search](#mongodb-with-vector-search-first-time-setup) above.

**Architecture:** The MongoDB profile runs 4 containers:
- `ere-mongodb` — MongoDB 8.2 as a single-node replica set with keyfile auth
- `ere-mongodb-init` — One-shot container that initializes the replica set and creates users
- `ere-mongot` — The vector search sidecar (syncs data via change streams, serves `$vectorSearch`)
- `ere-mongo-express` — Web GUI for inspecting documents

**Vector Search:** When mongot is available, the storage layer creates vector search indexes on the `entities` and `clusters` collections automatically. The engine uses `$vectorSearch` for similarity queries instead of loading all embeddings into memory.

**Licensing note:** MongoDB 8.x is licensed under the [Server Side Public License (SSPL)](https://www.mongodb.com/licensing/server-side-public-license), which is NOT an OSI-approved open-source license. The SSPL imposes restrictions on offering MongoDB as a managed service. If SSPL compliance is a concern for your deployment, see the FerretDB alternative below.

### PostgreSQL + pgvector

Relational storage with vector similarity search via the [pgvector](https://github.com/pgvector/pgvector) extension. Enables embedding-based ANN (approximate nearest neighbour) queries directly in the database.

```yaml
storage:
  backend: "postgres"
  postgres:
    host: "localhost"
    port: 5432
    database: "ere_prototype"
    user: "ere"
    password: "ere_dev_password"
    vector_dimension: 384  # Must match your embedding model
```

Install the driver: `poetry install --extras postgres`

Docker: `docker compose --profile postgres up -d`

The `PostgresStorage` class provides additional methods beyond the base interface:
- `store_cluster_embedding(cluster_id, embedding)` — Store a vector embedding for a cluster
- `find_similar_clusters(embedding, entity_type, limit, exclude_ids)` — pgvector-based ANN search

These are intended for production ERE implementations that generate embeddings from entity content using models like sentence-transformers.

### Roadmap: FerretDB

Due to MongoDB's SSPL licensing, the project roadmap includes support for [FerretDB](https://www.ferretdb.com/) as a drop-in replacement. FerretDB is:
- Licensed under Apache 2.0 (OSI-approved)
- Wire-protocol compatible with MongoDB (uses the same pymongo driver)
- Backed by PostgreSQL or SQLite for actual storage

When FerretDB support is validated, it will be usable by simply pointing the `mongodb.uri` to a FerretDB instance — no code changes required.

## Configuration

All behaviour is controlled via `config/ere_config.yaml`. Key sections:

```yaml
service:
  supported_entity_types: [...]   # Entity types this ERE handles

clustering:
  similarity_threshold: 0.80      # Min similarity to join existing cluster
  confidence_threshold: 0.5       # Min confidence to include in candidates
  max_candidates: 5               # Max candidates per response
  similarity_algorithm: "cosine"  # cosine | jaccard | levenshtein

messaging:
  backend: "redis"                # in_memory | redis
  redis:
    host: "localhost"             # Redis host (use "ersys-redis" in Docker)
    port: 6379
    request_channel: "ere_requests"
    response_channel: "ere_responses"

storage:
  backend: "in_memory"            # in_memory | mongodb | postgres
  mongodb:
    uri: "mongodb://ere:ere_dev_password@mongodb:27017/ere_prototype?authSource=admin&directConnection=true"
    database: "ere_prototype"
  postgres:
    host: "localhost"
    vector_dimension: 384         # Must match embedding model output

embedding:
  enabled: true                   # Enable HuggingFace embeddings
  model_name: "sentence-transformers/all-MiniLM-L6-v2"

property_extraction:              # Per-entity-type property extraction
  "ORGANIZATION":
    - name: "legal_name"
      xpath: "org:Organization/epo:hasLegalName"
      weight: 5.0                 # Highest weight — most discriminative
      filter: ["trim", "uppercase", "strip_company_suffixes", "strip_dots"]
    - name: "legal_identifier"
      xpath: "org:Organization/epo:hasLegalIdentifier"
      weight: 1.0                 # Low weight — structured IDs mislead embeddings
      filter: ["uppercase", "alphanumeric"]
    # ... additional properties (email, telephone, address, etc.)

logging:
  level: "INFO"                   # DEBUG | INFO | WARNING | ERROR
  traffic_log_payloads: true      # Log full JSON payloads
  traffic_log_max_content_length: 500  # Truncate entity content in logs
```

Two config files are provided:
- `config/ere_config.yaml` — Local development (Redis on localhost)
- `config/ere_config_docker.yaml` — Docker deployment (Redis via service name)

## Traffic Logging

When used as a testing platform for the ERS, the ERE provides structured, colour-coded console output for all message traffic:

### Incoming Requests

```
────────────────────────────────────────────────────────────────────────
▶ INCOMING REQUEST  [324fs3r345vx:01]
────────────────────────────────────────────────────────────────────────
  type:           EntityMentionResolutionRequest
  ere_request_id: 324fs3r345vx:01
  entity_triad:   TEDSWS / 324fs3r345vx / http://www.w3.org/ns/org#Organization
  content_type:   text/turtle
  content_size:   142 chars
  content:
    epd:ent005 a org:Organization; cccev:telephone "+44 1924306780" .
────────────────────────────────────────────────────────────────────────
```

### Outgoing Responses

```
────────────────────────────────────────────────────────────────────────
◀ OUTGOING RESPONSE  [324fs3r345vx:01]  (12.3ms)
────────────────────────────────────────────────────────────────────────
  type:           EntityMentionResolutionResponse
  ere_request_id: 324fs3r345vx:01
  entity_triad:   TEDSWS / 324fs3r345vx / http://www.w3.org/ns/org#Organization
  candidates:     2 cluster(s)
    ★ 324fs3r345vx-aa32wa                  conf=0.910  sim=0.880
    · 324fs3r345vx-bb45we                  conf=0.650  sim=0.620
────────────────────────────────────────────────────────────────────────
```

### Error Responses

```
────────────────────────────────────────────────────────────────────────
◀ ERROR RESPONSE  [bad-req-001]  (1.2ms)
────────────────────────────────────────────────────────────────────────
  type:           EREErrorResponse
  ere_request_id: bad-req-001
  error_type:     ere.exceptions.UnsupportedEntityTypeError
  error_title:    Unsupported entity type
  error_detail:   Entity type 'http://example.org/Unknown' is not supported.
────────────────────────────────────────────────────────────────────────
```

### Configuration

Control traffic logging verbosity in `ere_config.yaml`:

```yaml
logging:
  level: "DEBUG"                    # Set to DEBUG for full JSON payload dumps
  traffic_log_payloads: true        # Enable/disable content preview
  traffic_log_max_content_length: 500  # Truncate long entity content
```

Set `level: "DEBUG"` to also see the full JSON serialization of every message.

## Testing

Tests are organized into:

- **Unit tests** (`tests/test_*.py`) — Test individual modules in isolation
- **BDD feature tests** (`tests/features/*.feature` + `tests/step_defs/`) — Test contract compliance
- **Docker deployment tests** (`tests/features/docker_deployment.feature`) — End-to-end Docker smoke tests

### BDD Features

| Feature | What it tests |
|---------|---------------|
| `resolution.feature` | Core resolution: new entities, cluster joining, ranking |
| `idempotency.feature` | Repeated requests produce stable identical results |
| `error_handling.feature` | Proper EREErrorResponse for invalid requests |
| `advisory_constraints.feature` | Proposed/excluded cluster ID handling |
| `message_contract.feature` | Response schema compliance with ERS–ERE contract |
| `docker_deployment.feature` | Docker image build, container startup, Redis E2E, graceful shutdown |

### Running Tests

```bash
make test          # All tests (excludes Docker — fast, no Docker needed)
make test-bdd      # BDD scenarios only (excludes Docker)
make test-unit     # Unit tests only
make test-docker   # Docker deployment tests (builds image, starts stack)
make test-all      # ALL tests including Docker
make coverage      # Tests with coverage report (excludes Docker)
```

### Docker Deployment Tests

The `docker_deployment.feature` tests verify the full deployment pipeline:

1. **Image builds** — The Dockerfile produces a working image
2. **Container starts** — The ERE service starts and shows the banner
3. **Redis E2E** — A request published to Redis produces a response
4. **Error handling** — Invalid requests via Redis produce proper error responses
5. **Graceful shutdown** — SIGTERM causes clean exit with log message

These tests require Docker and Docker Compose. They use an isolated project name (`ere-test`) and a non-standard Redis port (6399) to avoid conflicts with running services. Run them with:

```bash
make test-docker
```

## Contract Compliance

This template implements the following contract guarantees:

- **Type discrimination** — `type` field enables polymorphic deserialization
- **Correlation** — `ere_request_id` links responses to requests
- **Positional selection** — Best candidate is always `candidates[0]`
- **Deterministic IDs** — Singleton cluster IDs derived from SHA-256 of entity triad
- **Advisory constraints** — `proposed_cluster_ids` and `excluded_cluster_ids` are hints, not mandates
- **Re-resolution** — Re-submitted entities are removed from old clusters before re-resolving
- **Idempotency** — Same request → same response (stable ordering)
- **Error model** — RFC-9457 structured errors via `EREErrorResponse`

## Make Targets

| Target | Description |
|--------|-------------|
| `install` | Install dependencies via Poetry |
| `lint` | Run ruff linter |
| `format` | Auto-format code |
| `test` | Run all tests (excludes Docker) |
| `test-bdd` | Run BDD tests only (excludes Docker) |
| `test-unit` | Run unit tests only |
| `test-docker` | Run Docker deployment BDD tests |
| `test-all` | Run ALL tests including Docker |
| `coverage` | Tests with coverage report |
| `run` | Start ERE locally (in-memory) |
| `run-redis` | Start ERE locally (Redis backend) |
| `docker-build` | Build Docker image |
| `docker-up` | Start ERE container only |
| `docker-up-redis` | Start ERE + Redis |
| `docker-up-mongodb` | Start ERE + MongoDB + Mongo Express |
| `docker-up-postgres` | Start ERE + PostgreSQL + pgAdmin |
| `docker-up-full` | Start all services + GUIs |
| `docker-up-override` | Start all via override compose file |
| `docker-down` | Stop all containers |
| `docker-down-volumes` | Stop and remove volumes |
| `docker-logs` | Tail all container logs |
| `docker-logs-ere` | Tail ERE logs only |
| `docker-ps` | Show container status |
| `docker-restart` | Restart full stack |
| `clean` | Remove Python caches |
| `clean-docker` | Remove Docker images/volumes |
| `clean-all` | Full cleanup |

## Extending

To build a production ERE from this template:

1. **Tune property extraction weights** — Adjust weights in the `property_extraction` config section based on your domain. Properties like `legal_name` should have high weight (most discriminative), while structured identifiers should have low weight (mislead embedding models).
2. **Tune similarity thresholds** — Adjust `similarity_threshold` (currently 0.80) based on evaluation results. Higher values reduce false positives but increase singletons that need manual curation.
3. **Choose a storage backend** — MongoDB with mongot for vector search at scale (100K+ entities), or PostgreSQL + pgvector as an alternative. Both are fully implemented.
4. **Add entity type handlers** — Extend the property extraction configuration to handle different entity types (e.g., PERSON, PROCEDURE) with specialized XPath selectors and filter chains.
5. **Consider a better embedding model** — The default `all-MiniLM-L6-v2` (384 dimensions) is lightweight but limited for very short texts and abbreviations. Larger models like `all-mpnet-base-v2` (768d) may improve quality at the cost of speed.
6. **Add exact-match signals** — For fields like `legal_identifier`, consider adding an exact-match booster alongside the embedding similarity to better detect true duplicates.
7. **Customize Docker** — Adjust resource limits, add health checks, or integrate with your orchestration platform (Kubernetes, ECS, etc.).

## License

This project is licensed under the [European Union Public Licence (EUPL) v1.2](LICENSE).

The EUPL is a copyleft license approved by the OSI (Open Source Initiative) and compatible with GPL v2/v3, AGPL v3, LGPL, MPL 2.0, and other major open-source licenses. It was created by the European Commission and is available in all EU official languages.

### Third-Party Licensing Notes

| Component | License | Notes |
|-----------|---------|-------|
| This project | EUPL v1.2 | OSI-approved, GPL-compatible |
| MongoDB 8.x | SSPL | NOT OSI-approved. See FerretDB alternative. |
| PostgreSQL | PostgreSQL License | Permissive, BSD-like |
| pgvector | PostgreSQL License | Same as PostgreSQL |
| Redis | BSD-3-Clause (server), MIT (client) | Permissive |
| FerretDB (roadmap) | Apache 2.0 | OSI-approved, EUPL-compatible |
| Python dependencies | Various (MIT, BSD, Apache) | All OSI-approved |

If your deployment requires fully OSI-compliant dependencies, use the PostgreSQL backend or wait for validated FerretDB support as a MongoDB alternative.
