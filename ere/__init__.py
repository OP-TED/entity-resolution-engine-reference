"""
ERE Prototype Template
======================

A modular, configurable Entity Resolution Engine (ERE) that implements
the ERS–ERE contract for entity resolution via asynchronous messaging.

Licensed under the European Union Public Licence (EUPL) v1.2.
See LICENSE file for full terms.

Modules:
    config           - YAML-based configuration loading and validation
    models           - Pydantic data models (messages, entities, clusters)
    engine           - Core resolution/clustering logic
    messaging        - Transport layer (Redis, in-memory)
    storage          - Storage interface and in-memory backend
    storage_mongodb  - MongoDB persistent storage backend
    storage_postgres - PostgreSQL + pgvector persistent storage backend
    service          - Top-level service orchestration
    traffic          - Structured traffic logging for incoming/outgoing messages
"""

__version__ = "0.1.0"
