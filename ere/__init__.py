"""
Entity Resolution Engine
=========================

A modular, configurable Entity Resolution Engine (ERE) that implements
the ERS–ERE contract for entity resolution via asynchronous messaging.

Licensed under the European Union Public Licence (EUPL) v1.2.
See LICENSE file for full terms.

Modules:
    config              - YAML-based configuration loading and validation
    models              - Pydantic data models (messages, entities, clusters)
    engine              - Core resolution/clustering logic
    messaging           - Transport layer (Redis, in-memory)
    storage             - Storage interface and in-memory backend
    storage_mongodb     - MongoDB persistent storage backend
    storage_postgres    - PostgreSQL + pgvector persistent storage backend
    property_extraction - Weighted property extraction pipeline
    preprocessing       - Text normalization filters
    rdf_parser          - RDF/Turtle parsing and property extraction
    embedder            - HuggingFace sentence-transformer embeddings
    blocking            - Blocking key computation for search space reduction
    health              - HTTP liveness/readiness probe server
    similarity_utils    - Shared vector similarity functions
    service             - Top-level service orchestration
    traffic             - Structured traffic logging
    main                - Entry point with concurrent consumer loop
"""

__version__ = "1.0.0"
