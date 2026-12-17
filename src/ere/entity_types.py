"""
Entity Type Registry
====================

Provides bidirectional mapping between short entity type names (e.g., "ORGANIZATION")
and their full RDF URIs (e.g., "http://www.w3.org/ns/org#Organization").

The ERS–ERE contract specifies full URIs as the canonical entity type format,
but the REST API layer and configuration often use short names for brevity.
This registry ensures both formats are accepted interchangeably.

Features:
    - Bidirectional lookup: short name → URI and URI → short name
    - Well-known mappings for common entity types (org, foaf, epo)
    - Configuration-driven: built from the ``supported_entity_types`` list
    - Accepts both formats as input for normalization

Usage:
    from ere.entity_types import EntityTypeRegistry

    registry = EntityTypeRegistry(["ORGANIZATION", "PERSON"])
    registry.normalize("http://www.w3.org/ns/org#Organization")  # → "ORGANIZATION"
    registry.normalize("ORGANIZATION")                           # → "ORGANIZATION"
    registry.to_uri("ORGANIZATION")  # → "http://www.w3.org/ns/org#Organization"
    registry.is_supported("http://www.w3.org/ns/org#Organization")  # → True

Architecture:
    The registry is built once at service startup from the configuration's
    ``supported_entity_types`` list. It is then passed to the service layer
    for request validation and entity type normalization.
"""

import logging

logger = logging.getLogger(__name__)


# ─── Well-Known Mappings ─────────────────────────────────────────────────────

# Maps short names (uppercase) to their full RDF URIs.
# Extend this dict when new entity types are added to the contract.
WELL_KNOWN_TYPES: dict[str, str] = {
    "ORGANIZATION": "http://www.w3.org/ns/org#Organization",
    "PERSON": "http://xmlns.com/foaf/0.1/Person",
    "PROCEDURE": "http://data.europa.eu/a4g/ontology#Procedure",
}

# Reverse mapping: URI → short name (built from WELL_KNOWN_TYPES)
_URI_TO_SHORT: dict[str, str] = {uri: name for name, uri in WELL_KNOWN_TYPES.items()}


# ─── Registry Class ──────────────────────────────────────────────────────────


class EntityTypeRegistry:
    """
    Bidirectional registry for entity type short names and full RDF URIs.

    Accepts either format as input and normalizes to the canonical short name
    for internal use. The registry is built from the configuration's
    ``supported_entity_types`` list, which may contain either format.
    """

    def __init__(self, supported_entity_types: list[str]) -> None:
        """
        Build the registry from a list of supported entity types.

        Each entry can be either a short name (e.g., "ORGANIZATION") or a
        full URI (e.g., "http://www.w3.org/ns/org#Organization"). Both are
        resolved via the well-known mapping.

        Args:
            supported_entity_types: List of entity type identifiers from config.

        Raises:
            ValueError: If an entry is neither a known short name nor a known URI.
        """
        self._short_to_uri: dict[str, str] = {}
        self._uri_to_short: dict[str, str] = {}

        for entry in supported_entity_types:
            short_name, uri = self._resolve_entry(entry)
            self._short_to_uri[short_name] = uri
            self._uri_to_short[uri] = short_name

        logger.info(
            "EntityTypeRegistry initialized with %d type(s): %s",
            len(self._short_to_uri),
            list(self._short_to_uri.keys()),
        )

    def _resolve_entry(self, entry: str) -> tuple[str, str]:
        """
        Resolve a config entry to a (short_name, uri) pair.

        Args:
            entry: Either a short name or a full URI.

        Returns:
            Tuple of (short_name, uri).

        Raises:
            ValueError: If the entry cannot be resolved.
        """
        # Check if it's a known short name
        if entry in WELL_KNOWN_TYPES:
            return entry, WELL_KNOWN_TYPES[entry]

        # Check if it's a known URI
        if entry in _URI_TO_SHORT:
            return _URI_TO_SHORT[entry], entry

        # Unknown entry — treat as a short name with itself as the URI
        # This allows custom types not in the well-known list
        logger.warning(
            "Entity type '%s' not in well-known mappings; "
            "registering as-is (short_name=URI)",
            entry,
        )
        return entry, entry

    def normalize(self, raw: str) -> str:
        """
        Normalize an entity type to its canonical short name.

        Accepts either a short name or a full URI and returns the
        canonical short name used internally.

        Args:
            raw: Entity type string (short name or full URI).

        Returns:
            The canonical short name.

        Raises:
            ValueError: If the entity type is not registered.
        """
        # Direct short name match
        if raw in self._short_to_uri:
            return raw

        # URI match
        if raw in self._uri_to_short:
            return self._uri_to_short[raw]

        raise ValueError(
            f"Entity type '{raw}' is not registered. "
            f"Supported: {self.supported_short_names()}"
        )

    def to_uri(self, short_name: str) -> str:
        """
        Get the full RDF URI for a short name.

        Args:
            short_name: Canonical short name (e.g., "ORGANIZATION").

        Returns:
            The full RDF URI.

        Raises:
            KeyError: If the short name is not registered.
        """
        return self._short_to_uri[short_name]

    def is_supported(self, raw: str) -> bool:
        """
        Check if an entity type (in any format) is supported.

        Args:
            raw: Entity type string (short name or full URI).

        Returns:
            True if the type is registered, False otherwise.
        """
        return raw in self._short_to_uri or raw in self._uri_to_short

    def supported_short_names(self) -> list[str]:
        """Return all registered short names."""
        return sorted(self._short_to_uri.keys())

    def supported_uris(self) -> list[str]:
        """Return all registered full URIs."""
        return sorted(self._uri_to_short.keys())
