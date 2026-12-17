# Class Diagrams

This document contains UML class diagrams for the Entity Resolution Engine, showing type hierarchies, abstract interfaces, relationships, and key method signatures.

For runtime behaviour, see [sequence-diagrams.md](sequence-diagrams.md). For component architecture, see [architecture.md](architecture.md).

---

## 1. ERE Service Package (`ere/`)

The core service package implements the Resolution Engine, Storage backends, Messaging brokers, and supporting infrastructure. The architecture is built around three key abstractions:

- **StorageBackend** — Persistence interface with three implementations
- **MessageBroker** — Transport interface with two implementations
- **SimilarityAlgorithm** — Comparison strategy with three implementations

```mermaid
classDiagram
    class StorageBackend {
        <<abstract>>
        +store_entity(entity: StoredEntity) None
        +get_entity(source_id, request_id, entity_type) StoredEntity?
        +get_cluster(cluster_id) Cluster?
        +get_all_clusters(entity_type?) list~Cluster~
        +create_cluster(cluster: Cluster) None
        +add_entity_to_cluster(cluster_id, entity) None
        +store_cluster_embedding(cluster_id, embedding) None
        +clear_all() None
    }

    class InMemoryStorage {
        -_entities: dict
        -_clusters: dict
        +_entity_key(source_id, request_id, entity_type) str
    }

    class MongoDBStorage {
        -_config: StorageMongoConfig
        -_client: MongoClient
        -_db: Database
        -_entities: Collection
        -_clusters: Collection
        +find_similar_clusters(embedding, entity_type, limit, exclude_ids) list
        -_ensure_indexes() None
        -_create_vector_index(collection, name) None
        -_find_similar_clusters_fallback(...) list
    }

    class PostgresStorage {
        -_config: StoragePostgresConfig
        -_conn: psycopg.Connection
        +find_similar_clusters(embedding, entity_type, limit, exclude_ids) list
        +store_cluster_embedding(cluster_id, embedding) None
        -_ensure_schema() None
        -_get_cluster_members(cluster_id) list~StoredEntity~
    }

    class MessageBroker {
        <<abstract>>
        +publish_response(message: EREMessage) None
        +consume_request() EntityMentionResolutionRequest?
        +close() None
    }

    class InMemoryBroker {
        -_request_queue: deque
        -_response_queue: deque
        +enqueue_request(data: dict) None
        +get_responses() list
        +get_last_response() dict?
        +clear() None
    }

    class RedisBroker {
        -_config: MessagingConfig
        -_redis: Redis
        -_request_channel: str
        -_response_channel: str
        -_poll_timeout: int
    }

    class SimilarityAlgorithm {
        <<abstract>>
        +compute(content_a: str, content_b: str) float
        +_normalize_score(score: float) float
    }

    class CosineSimilarity {
        +compute(content_a, content_b) float
    }

    class JaccardSimilarity {
        +compute(content_a, content_b) float
    }

    class LevenshteinSimilarity {
        +compute(content_a, content_b) float
    }

    class ResolutionEngine {
        -_config: ClusteringConfig
        -_storage: StorageBackend
        -_embedder: HuggingFaceEmbedder?
        -_similarity: SimilarityAlgorithm
        +resolve(entity_mention, proposed?, excluded?) ResolutionResult
        -_compute_canonical_id(identifier) str
    }

    class EREService {
        -_config: EREConfig
        -_engine: ResolutionEngine
        -_broker: MessageBroker
        -_storage: StorageBackend
        -_supported_types: set
        -_traffic: TrafficLogger
        +process_request(request) None
        -_validate_request(request) None
        -_publish_error(request, error_type, ...) None
    }

    class HuggingFaceEmbedder {
        +config: EmbeddingConfig
        -_model: SentenceTransformer?
        +embed(text: str) list~float~
        +embed_many(texts: Iterable) list~list~float~~
        -_load_model() Model?
        -_cache_path(text) Path
        -_fallback_embedding(text) list~float~
    }

    class TrafficLogger {
        -_logger: Logger
        -_log_payloads: bool
        -_max_content_len: int
        -_request_times: dict
        +log_incoming(request) None
        +log_outgoing(response) None
        +log_payload_json(direction, message) None
    }

    class ResolutionResult {
        +entity_mention_id: EntityMentionIdentifier
        +candidates: list~ClusterReference~
    }

    StorageBackend <|.. InMemoryStorage
    StorageBackend <|.. MongoDBStorage
    StorageBackend <|.. PostgresStorage
    MessageBroker <|.. InMemoryBroker
    MessageBroker <|.. RedisBroker
    SimilarityAlgorithm <|.. CosineSimilarity
    SimilarityAlgorithm <|.. JaccardSimilarity
    SimilarityAlgorithm <|.. LevenshteinSimilarity
    ResolutionEngine --> StorageBackend : uses
    ResolutionEngine --> SimilarityAlgorithm : uses
    ResolutionEngine --> HuggingFaceEmbedder : optional
    EREService --> ResolutionEngine : delegates to
    EREService --> MessageBroker : publishes via
    EREService --> StorageBackend : shares with engine
    EREService --> TrafficLogger : logs via
```

### Design Decisions

- **Strategy Pattern** for Storage, Messaging, and Similarity — enables swapping implementations without changing business logic
- **Abstract Base Classes** (ABC) define the contracts; concrete classes focus on backend-specific details
- **Optional Embedder** — the engine works with text-only similarity when embeddings are disabled
- **TrafficLogger** is separate from standard Python logging to provide structured, coloured message flow output

### Extension Points

To add a new storage backend:
1. Create a new class implementing `StorageBackend`
2. Add the backend name to `StorageConfig.backend` validation
3. Add a case to `create_storage()` factory function

To add a new similarity algorithm:
1. Create a new class extending `SimilarityAlgorithm`
2. Add a case to `create_similarity_algorithm()` factory

---

## 2. ERE Client Package (`src/ere-client/src/ere_client/`)

The client package provides a CLI tool for interacting with the ERE service. It handles configuration, transport, message construction, and display formatting.

```mermaid
classDiagram
    class RedisTransport {
        -_config: RedisConfig
        -_redis: Redis
        -_request_channel: str
        -_response_channel: str
        +publish_request(data: dict) None
        +consume_response(timeout: int) dict?
        +consume_responses_stream(poll_interval: int) Generator
        +ping() bool
        +queue_length(channel: str) int
        +flush_channel(channel: str) int
        +close() None
    }

    class ClientConfig {
        +redis: RedisConfig
        +defaults: DefaultsConfig
        +response: ResponseConfig
    }

    class RedisConfig {
        +host: str
        +port: int
        +password: str?
        +db: int
        +request_channel: str
        +response_channel: str
    }

    class DefaultsConfig {
        +source_id: str
        +entity_type: str
        +content_type: str
    }

    class ResponseConfig {
        +timeout: int
        +poll_interval: int
    }

    class EntityMentionIdentifier {
        +source_id: str
        +request_id: str
        +entity_type: str
    }

    class EntityMention {
        +identifiedBy: EntityMentionIdentifier
        +content_type: str
        +content: str
        +parsed_representation: str?
        +context: str?
    }

    class ClusterReference {
        +cluster_id: str
        +confidence_score: float
        +similarity_score: float
    }

    class EntityMentionResolutionRequest {
        +type: Literal
        +ere_request_id: str
        +timestamp: datetime?
        +entity_mention: EntityMention
        +proposed_cluster_ids: list?
        +excluded_cluster_ids: list?
    }

    class EntityMentionResolutionResponse {
        +type: Literal
        +ere_request_id: str
        +timestamp: datetime?
        +entity_mention_id: EntityMentionIdentifier
        +candidates: list~ClusterReference~
    }

    class EREErrorResponse {
        +type: Literal
        +ere_request_id: str
        +timestamp: datetime?
        +error_type: str
        +error_title: str?
        +error_detail: str?
        +error_trace: str?
    }

    ClientConfig *-- RedisConfig
    ClientConfig *-- DefaultsConfig
    ClientConfig *-- ResponseConfig
    RedisTransport --> RedisConfig : configured by
    EntityMentionResolutionRequest *-- EntityMention
    EntityMention *-- EntityMentionIdentifier
    EntityMentionResolutionResponse *-- EntityMentionIdentifier
    EntityMentionResolutionResponse *-- "0..*" ClusterReference
```

### Design Decisions

- **Composition** for ClientConfig — each section is a separate Pydantic model for independent validation
- **Separate Transport class** — decouples Redis communication from CLI logic for testability
- **Mirrored models** — client-side models mirror the ERE service models for type safety
- **Generator-based streaming** — `consume_responses_stream` enables efficient continuous listening without buffering

### Thread Safety

- `ClientConfig`, `RedisConfig`, `DefaultsConfig`, `ResponseConfig` are immutable data models — safe to share
- `RedisTransport` holds its own connection — do not share across threads without synchronization
- Each CLI command creates its own transport instance for clean resource lifecycle
