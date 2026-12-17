"""
Main Entry Point
================

Starts the ERE service consumer loop.
Loads configuration, initializes all components, and begins consuming
resolution requests from the messaging channel.

Features:
    - Command-line argument parsing for config file path
    - Environment variable override via ERE_CONFIG
    - Graceful shutdown on SIGINT/SIGTERM signals
    - Coloured startup banner with configuration summary
    - Full component initialization (storage, broker, embedder, engine, service)

Usage:
    python -m ere.main
    python -m ere.main --config path/to/config.yaml
    ERE_CONFIG=config/ere_config_docker.yaml python -m ere.main

Dependencies:
    - ere.config: Configuration loading and validation.
    - ere.embedder: Optional embedding generation.
    - ere.engine: Resolution algorithm.
    - ere.messaging: Message transport (Redis or InMemory).
    - ere.service: Request processing orchestration.
    - ere.storage: Persistence (InMemory, MongoDB, or PostgreSQL).

Architecture:
    Follows the **Composition Root** pattern: all dependencies are wired
    together at the top level in ``main()``, then the consumer loop runs
    until a shutdown signal is received. No global mutable state exists
    outside the signal handler flag.

The service runs indefinitely, processing requests as they arrive.
Use Ctrl+C (SIGINT) for graceful shutdown.
"""

import argparse
import logging
import os
import signal
import time
from pathlib import Path

from ere.config import load_config
from ere.embedder import create_embedder
from ere.engine import ResolutionEngine
from ere.entity_types import EntityTypeRegistry
from ere.messaging import create_broker
from ere.models import EntityMentionResolutionRequest, EREMessage, FullRebuildRequest
from ere.property_extraction import PropertyExtractionPipeline
from ere.rdf_parser import RDFParser
from ere.service import EREService
from ere.storage import create_storage

# ─── ANSI Colours for Banner ─────────────────────────────────────────────────

CYAN = "\033[1;36m"
GREEN = "\033[1;32m"
YELLOW = "\033[1;33m"
DIM = "\033[2m"
RESET = "\033[0m"

# ─── Globals for signal handling ─────────────────────────────────────────────

_running = True


def _signal_handler(signum, frame):
    """Handle shutdown signals gracefully."""
    global _running
    _running = False
    logging.getLogger(__name__).info("Shutdown signal received, stopping...")


def _print_banner(config) -> None:
    """Print a startup banner with service configuration summary."""
    banner = f"""
{CYAN}╔══════════════════════════════════════════════════════════════════════╗
║                                                                      ║
║   ███████╗██████╗ ███████╗                                           ║
║   ██╔════╝██╔══██╗██╔════╝                                           ║
║   █████╗  ██████╔╝█████╗                                             ║
║   ██╔══╝  ██╔══██╗██╔══╝                                             ║
║   ███████╗██║  ██║███████╗                                           ║
║   ╚══════╝╚═╝  ╚═╝╚══════╝                                           ║
║                                                                      ║
║   Entity Resolution Engine                                           ║
║                                                                      ║
╚══════════════════════════════════════════════════════════════════════╝{RESET}

{GREEN}  Service:{RESET}     {config.service.name} v{config.service.version}
{GREEN}  Messaging:{RESET}   {config.messaging.backend}"""

    if config.messaging.backend == "redis":
        banner += f" → {config.messaging.redis.host}:{config.messaging.redis.port}/{config.messaging.redis.db}"

    banner += f"""
{GREEN}  Storage:{RESET}     {config.storage.backend}
{GREEN}  Algorithm:{RESET}   {config.clustering.similarity_algorithm} (threshold: {config.clustering.similarity_threshold})
{GREEN}  Candidates:{RESET}  max {config.clustering.max_candidates}
{GREEN}  Log level:{RESET}   {config.logging.level}
{GREEN}  Traffic log:{RESET} {"enabled" if config.logging.traffic_log_payloads else "disabled"}

{YELLOW}  Entity types:{RESET}"""

    for et in config.service.supported_entity_types:
        banner += f"\n    • {et}"

    if config.messaging.backend == "redis":
        banner += f"""

{DIM}  Channels:{RESET}
    {DIM}requests  → {config.messaging.redis.request_channel}{RESET}
    {DIM}responses ← {config.messaging.redis.response_channel}{RESET}"""

    # Show property extraction info
    if config.property_extraction.entity_types:
        banner += f"\n\n{YELLOW}  Property extraction:{RESET}"
        for et, props in config.property_extraction.entity_types.items():
            banner += f"\n    • {et} ({len(props)} properties)"

    banner += f"\n\n{DIM}  Press Ctrl+C to stop.{RESET}\n"

    print(banner)


# ─── Main ────────────────────────────────────────────────────────────────────


def _dispatch_message(service: EREService, message: EREMessage) -> None:
    """
    Route an incoming message to the appropriate service handler.

    Uses isinstance-based dispatch on the discriminated union result
    from the message broker.

    Args:
        service: The ERE service instance.
        message: The deserialized message (any supported type).
    """
    if isinstance(message, EntityMentionResolutionRequest):
        service.process_request(message)
    elif isinstance(message, FullRebuildRequest):
        service.process_rebuild(message)
    else:
        logging.getLogger(__name__).warning(
            "Unknown message type '%s' (id=%s) — skipping",
            message.type,
            message.ere_request_id,
        )


def main() -> None:
    """
    Main entry point for the ERE service.

    Parses command-line arguments, loads configuration, initializes components,
    and enters the consumer loop.
    """
    # Parse arguments
    parser = argparse.ArgumentParser(description="Entity Resolution Engine Service")
    parser.add_argument(
        "--config",
        type=str,
        default=os.getenv("ERE_CONFIG", "config/ere_config.yaml"),
        help="Path to YAML configuration file (default: config/ere_config.yaml or ERE_CONFIG)",
    )
    args = parser.parse_args()

    # Load configuration
    config_path = Path(args.config)
    config = load_config(config_path)

    # Configure logging
    logging.basicConfig(level=config.logging.level, format=config.logging.format)
    logger = logging.getLogger(__name__)

    # Print startup banner
    _print_banner(config)

    logger.info(
        "Starting %s v%s",
        config.service.name,
        config.service.version,
    )
    logger.info("Supported entity types: %s", config.service.supported_entity_types)
    logger.info("Messaging backend: %s", config.messaging.backend)
    logger.info("Storage backend: %s", config.storage.backend)
    logger.info("Similarity algorithm: %s", config.clustering.similarity_algorithm)
    logger.info(
        "Traffic logging: %s (max content: %d chars)",
        "enabled" if config.logging.traffic_log_payloads else "disabled",
        config.logging.traffic_log_max_content_length,
    )

    # Initialize components
    storage = create_storage(config.storage)
    broker = create_broker(config.messaging)
    embedder = create_embedder(config.embedding) if config.embedding.enabled else None

    # Build property extraction pipeline registry
    # Keys in the config may be short names (e.g., "ORGANIZATION") or full URIs.
    # Normalize them through the entity type registry so they match the canonical
    # form used by the service layer after entity_type normalization.
    entity_type_registry = EntityTypeRegistry(config.service.supported_entity_types)
    property_pipelines: dict[str, PropertyExtractionPipeline] = {}
    if config.property_extraction.entity_types:
        if embedder is None:
            logger.warning(
                "Property extraction is configured but embeddings are disabled. "
                "Skipping pipeline creation — full-content comparison will be used."
            )
        else:
            parser = RDFParser()
            for entity_type_key, properties in config.property_extraction.entity_types.items():
                # Normalize the config key to the canonical short name
                if entity_type_registry.is_supported(entity_type_key):
                    normalized_key = entity_type_registry.normalize(entity_type_key)
                else:
                    normalized_key = entity_type_key
                    logger.warning(
                        "Property extraction key '%s' not in supported_entity_types — "
                        "using as-is",
                        entity_type_key,
                    )
                property_pipelines[normalized_key] = PropertyExtractionPipeline(
                    properties=properties,
                    embedder=embedder,
                    parser=parser,
                )
                logger.info(
                    "Created property extraction pipeline for '%s' with %d properties",
                    normalized_key,
                    len(properties),
                )

    engine = ResolutionEngine(
        config=config.clustering,
        storage=storage,
        embedder=embedder,
        property_pipelines=property_pipelines if property_pipelines else None,
    )
    service = EREService(config=config, engine=engine, broker=broker, storage=storage)

    # Validate vector_dimension consistency
    if embedder and config.storage.backend == "mongodb":
        model_dim = len(embedder.embed("test"))
        configured_dim = config.storage.mongodb.vector_dimension
        if model_dim != configured_dim:
            logger.error(
                "DIMENSION MISMATCH: embedding model produces %d-dim vectors "
                "but storage.mongodb.vector_dimension is configured as %d. "
                "Fix the config to avoid vector search failures.",
                model_dim, configured_dim,
            )
            raise SystemExit(1)
    elif embedder and config.storage.backend == "postgres":
        model_dim = len(embedder.embed("test"))
        configured_dim = config.storage.postgres.vector_dimension
        if model_dim != configured_dim:
            logger.error(
                "DIMENSION MISMATCH: embedding model produces %d-dim vectors "
                "but storage.postgres.vector_dimension is configured as %d.",
                model_dim, configured_dim,
            )
            raise SystemExit(1)

    # Warm up the embedding model (loads weights into memory on first call)
    if embedder and config.storage.backend not in ("mongodb", "postgres"):
        logger.info("Warming up embedding model...")
        embedder.embed("warmup")
        logger.info("Embedding model ready.")

    # Register signal handlers for graceful shutdown
    signal.signal(signal.SIGINT, _signal_handler)
    signal.signal(signal.SIGTERM, _signal_handler)

    # Start health check server
    from ere.health import start_health_server, set_ready
    health_server = start_health_server()
    set_ready(True)

    # Consumer loop — single-threaded or multi-threaded based on config
    workers = config.limits.workers
    logger.info("Entering consumer loop — %d worker(s), waiting for requests...", workers)

    if workers <= 1:
        # Sequential processing (original behavior)
        try:
            while _running:
                try:
                    message = broker.consume_request()
                except Exception as e:
                    logger.warning("Consumer error (will retry in 2s): %s", e)
                    time.sleep(2)
                    continue
                if message is not None:
                    _dispatch_message(service, message)
        except KeyboardInterrupt:
            pass
        finally:
            set_ready(False)
            broker.close()
            logger.info("ERE service stopped.")
    else:
        # Concurrent processing with thread pool
        from concurrent.futures import ThreadPoolExecutor

        pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="ere-worker")
        try:
            while _running:
                try:
                    message = broker.consume_request()
                except Exception as e:
                    logger.warning("Consumer error (will retry in 2s): %s", e)
                    time.sleep(2)
                    continue
                if message is not None:
                    pool.submit(_dispatch_message, service, message)
        except KeyboardInterrupt:
            pass
        finally:
            set_ready(False)
            logger.info("Shutting down worker pool (waiting for in-flight requests)...")
            pool.shutdown(wait=True, cancel_futures=False)
            broker.close()
            logger.info("ERE service stopped.")


if __name__ == "__main__":
    main()
