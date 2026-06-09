"""
ERE Client
==========

CLI tool for testing the ERE prototype by publishing entity resolution
requests to Redis and consuming/displaying responses.

This client simulates the ERS (Entity Resolution System) side of the
ERS–ERE contract, allowing developers to:
    - Send resolution requests to a running ERE instance
    - Monitor responses in real time
    - Inspect queue state and connectivity
    - Replay requests from JSON files

Modules:
    cli        — Click-based command-line interface (entry point)
    config     — YAML configuration loading and validation
    models     — Pydantic models for the ERS–ERE message contract
    transport  — Redis communication (publish requests, consume responses)
    display    — Rich-based formatted terminal output

Licensed under the European Union Public Licence (EUPL) v1.2.
"""

__version__ = "0.1.0"
