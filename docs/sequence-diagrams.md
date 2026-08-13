# Sequence Diagrams

This document contains Mermaid sequence diagrams depicting the runtime message flows between components in the Entity Resolution Engine. Each diagram shows a specific interaction pattern with participants, message types, and decision points.

For the overall component architecture, see [architecture.md](architecture.md). For class hierarchies, see [class-diagrams.md](class-diagrams.md).

---

## 1. Resolution Request Flow (Happy Path)

The primary flow shows a complete end-to-end resolution request from the ERE Client through the service to storage and back. This is the core operation of the system.

```mermaid
sequenceDiagram
    participant Client as ERE Client (CLI)
    participant Redis as Redis Broker
    participant Service as EREService
    participant Engine as ResolutionEngine
    participant Storage as StorageBackend
    participant Embedder as HuggingFaceEmbedder
    participant Traffic as TrafficLogger

    Client->>Redis: RPUSH ere:requests (JSON)
    Redis-->>Service: BLPOP ere:requests
    Service->>Traffic: log_incoming(request)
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
        Engine->>Storage: store_entity(entity)
        Engine->>Storage: add_entity_to_cluster(cluster_id, entity)
    else new singleton
        Engine->>Engine: _compute_canonical_id(triad)
        Engine->>Storage: store_entity(entity)
        Engine->>Storage: create_cluster(new_cluster)
    end
    Engine-->>Service: ResolutionResult(candidates)
    Service->>Service: Construct response
    Service->>Redis: RPUSH ere:responses (JSON)
    Service->>Traffic: log_outgoing(response)
    Redis-->>Client: BLPOP ere:responses
```

### Key Points

- The ERE is engine-authoritative: it decides cluster assignments regardless of advisory constraints
- The best candidate is always placed first in the response (ERS selects positionally)
- Embeddings are generated once per request and reused for both entity and cluster storage
- The similarity loop compares against all clusters of the same entity type

---

## 2. Error Handling Flow

Shows how the service handles three types of validation errors. Each error results in an `EREErrorResponse` being published back to the client.

```mermaid
sequenceDiagram
    participant Client as ERE Client
    participant Redis as Redis Broker
    participant Service as EREService
    participant Traffic as TrafficLogger

    Client->>Redis: RPUSH ere:requests (invalid JSON)
    Redis-->>Service: BLPOP ere:requests
    Service->>Traffic: log_incoming(request)
    Service->>Service: _validate_request()
    alt Unsupported entity type
        Service->>Service: raise UnsupportedEntityTypeError
    else Content too large
        Service->>Service: raise ContentTooLargeError
    else Empty content
        Service->>Service: raise MalformedRequestError
    end
    Service->>Service: _publish_error()
    Service->>Redis: RPUSH ere:responses (EREErrorResponse)
    Service->>Traffic: log_outgoing(error_response)
    Redis-->>Client: BLPOP ere:responses
```

### Key Points

- Validation occurs before resolution — invalid requests never reach the engine
- Error responses follow RFC-9457 (Problem Details for HTTP APIs) structure
- Stack traces are only included in DEBUG mode (never in production)
- All three error types produce the same `EREErrorResponse` message format

---

## 3. CLI Command Interactions

Shows the interaction patterns for each ERE Client CLI command.

```mermaid
sequenceDiagram
    participant User as User (Terminal)
    participant CLI as ERE Client CLI
    participant Transport as RedisTransport
    participant Redis as Redis Server

    Note over User, Redis: resolve command
    User->>CLI: ere-client resolve "Acme Corp"
    CLI->>CLI: Build request (UUID, defaults)
    CLI->>Transport: publish_request(data)
    Transport->>Redis: RPUSH ere:requests
    CLI->>Transport: consume_response(timeout=30)
    Transport->>Redis: BLPOP ere:responses
    Redis-->>Transport: response JSON
    Transport-->>CLI: parsed response dict
    CLI->>User: display_response(response)

    Note over User, Redis: listen command
    User->>CLI: ere-client listen
    loop until Ctrl+C
        CLI->>Transport: consume_responses_stream()
        Transport->>Redis: BLPOP ere:responses (poll_interval)
        Redis-->>Transport: response JSON
        Transport-->>CLI: yield response
        CLI->>User: display_response(response)
    end

    Note over User, Redis: status command
    User->>CLI: ere-client status
    CLI->>Transport: ping()
    Transport->>Redis: PING
    Redis-->>Transport: PONG
    CLI->>Transport: queue_length(channels)
    Transport->>Redis: LLEN
    Redis-->>Transport: count
    CLI->>User: display_status(connected, lengths)

    Note over User, Redis: send-file command
    User->>CLI: ere-client send-file request.json
    CLI->>CLI: Load and validate JSON file
    CLI->>Transport: publish_request(data)
    Transport->>Redis: RPUSH ere:requests
    CLI->>Transport: consume_response(timeout)
    Transport-->>CLI: response or timeout
    CLI->>User: display_response(response)
```

### Key Points

- Each command creates its own `RedisTransport` instance (clean resource management)
- The `resolve` command auto-generates UUIDs and applies config defaults
- The `listen` command runs indefinitely using a generator-based stream
- The `send-file` command validates the JSON type field before sending

---

## 4. MongoDB Storage Operations

Shows the interactions between the Resolution Engine and the MongoDB storage backend during entity resolution operations.

```mermaid
sequenceDiagram
    participant Engine as ResolutionEngine
    participant Storage as MongoDBStorage
    participant Entities as entities collection
    participant Clusters as clusters collection
    participant VectorSearch as Atlas Vector Search

    Note over Engine, VectorSearch: Entity Storage
    Engine->>Storage: store_entity(entity)
    Storage->>Entities: updateOne(triad, $set: doc, upsert: true)
    Entities-->>Storage: ack

    Note over Engine, VectorSearch: Cluster Lookup
    Engine->>Storage: get_all_clusters(entity_type)
    Storage->>Clusters: find({entity_type: type})
    Clusters-->>Storage: cursor[documents]
    Storage-->>Engine: list[Cluster]

    Note over Engine, VectorSearch: Cluster Creation
    Engine->>Storage: create_cluster(cluster)
    Storage->>Clusters: insertOne({cluster_id, entity_type, members, embedding})
    Clusters-->>Storage: ack

    Note over Engine, VectorSearch: Vector Similarity Search
    Engine->>Storage: find_similar_clusters(embedding, entity_type)
    Storage->>VectorSearch: $vectorSearch(embedding, numCandidates, filter)
    VectorSearch-->>Storage: results[{cluster_id, score}]
    Storage-->>Engine: list[(cluster_id, similarity)]

    Note over Engine, VectorSearch: Fallback (no Atlas Search)
    Engine->>Storage: find_similar_clusters(embedding, entity_type)
    Storage->>Clusters: find({entity_type, embedding: {$exists}})
    Clusters-->>Storage: all cluster embeddings
    Storage->>Storage: in-memory cosine similarity scan
    Storage-->>Engine: list[(cluster_id, similarity)]
```

### Key Points

- Entity storage uses upsert semantics for idempotent re-submissions
- Atlas Vector Search ($vectorSearch) is attempted first for ANN queries
- If Atlas Search is unavailable (community MongoDB), falls back to in-memory cosine
- Cluster members are embedded documents within the cluster document

---

## 5. PostgreSQL + pgvector Storage Operations

Shows the interactions between the Resolution Engine and the PostgreSQL storage backend with pgvector extension.

```mermaid
sequenceDiagram
    participant Engine as ResolutionEngine
    participant Storage as PostgresStorage
    participant PG as PostgreSQL
    participant pgvector as pgvector Extension

    Note over Engine, pgvector: Schema Initialization
    Storage->>PG: CREATE EXTENSION IF NOT EXISTS vector
    Storage->>PG: CREATE TABLE entities (... embedding vector(384))
    Storage->>PG: CREATE TABLE clusters (... embedding vector(384))
    Storage->>PG: CREATE INDEX ... USING hnsw (embedding vector_cosine_ops)

    Note over Engine, pgvector: Entity Storage
    Engine->>Storage: store_entity(entity)
    Storage->>PG: INSERT INTO entities ... ON CONFLICT DO UPDATE
    PG-->>Storage: ack

    Note over Engine, pgvector: Cluster Creation
    Engine->>Storage: create_cluster(cluster)
    Storage->>PG: INSERT INTO clusters (cluster_id, entity_type, representative_content)
    Storage->>PG: UPDATE entities SET cluster_id WHERE triad matches
    PG-->>Storage: ack

    Note over Engine, pgvector: ANN Similarity Search
    Engine->>Storage: find_similar_clusters(embedding, entity_type)
    Storage->>PG: SELECT cluster_id, 1 - (embedding <=> query) AS similarity
    PG->>pgvector: HNSW index scan (cosine distance)
    pgvector-->>PG: approximate nearest neighbours
    PG-->>Storage: rows[(cluster_id, similarity)]
    Storage-->>Engine: list[(cluster_id, similarity)]

    Note over Engine, pgvector: Embedding Update
    Engine->>Storage: store_cluster_embedding(cluster_id, embedding)
    Storage->>PG: UPDATE clusters SET embedding = vector WHERE cluster_id = ...
    PG-->>Storage: ack
```

### Key Points

- HNSW (Hierarchical Navigable Small World) indexes are used for ANN search
- HNSW requires no training data and provides good recall on small datasets
- The `<=>` operator computes cosine distance (1 - similarity)
- Schema and indexes are created automatically on first connection
- Entity storage uses `INSERT ... ON CONFLICT` for idempotent upserts

---

## 6. Messaging Layer (InMemory vs Redis)

Shows the two messaging backend paths — InMemoryBroker for testing and RedisBroker for production.

```mermaid
sequenceDiagram
    participant Test as Test Code
    participant InMem as InMemoryBroker
    participant Queue as deque (in-process)

    participant Client as ERE Client
    participant RedisBr as RedisBroker
    participant Redis as Redis Server
    participant Service as EREService

    Note over Test, Queue: InMemory Path (Testing)
    Test->>InMem: enqueue_request(data)
    InMem->>Queue: _request_queue.append(data)
    Test->>InMem: consume_request()
    InMem->>Queue: _request_queue.popleft()
    Queue-->>InMem: raw dict
    InMem->>InMem: model_validate(raw)
    InMem-->>Test: EntityMentionResolutionRequest

    Test->>InMem: publish_response(message)
    InMem->>Queue: _response_queue.append(data)
    Test->>InMem: get_responses()
    InMem-->>Test: list[response_dicts]

    Note over Client, Service: Redis Path (Production)
    Client->>RedisBr: publish_request(data) [client-side]
    RedisBr->>Redis: RPUSH ere:requests (JSON)

    Service->>RedisBr: consume_request() [service-side]
    RedisBr->>Redis: BLPOP ere:requests (timeout=5)
    Redis-->>RedisBr: (channel, raw_json)
    RedisBr->>RedisBr: json.loads + model_validate
    RedisBr-->>Service: EntityMentionResolutionRequest

    Service->>RedisBr: publish_response(message)
    RedisBr->>Redis: RPUSH ere:responses (JSON)

    Client->>RedisBr: consume_response(timeout=30) [client-side]
    RedisBr->>Redis: BLPOP ere:responses
    Redis-->>RedisBr: (channel, raw_json)
    RedisBr-->>Client: parsed response dict
```

### Key Points

- InMemoryBroker uses Python deques — no serialization overhead, synchronous
- RedisBroker uses Redis LISTs with RPUSH (publish) and BLPOP (consume)
- BLPOP blocks efficiently without busy-waiting (server-side wait)
- Both backends validate incoming messages via Pydantic model_validate
- The InMemoryBroker provides `get_responses()` and `get_last_response()` for test assertions
