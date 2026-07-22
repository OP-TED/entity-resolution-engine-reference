"""
RDF/TTL Parser Module
=====================

Parses RDF/TTL (Turtle) content using rdflib and extracts property values
via configured XPath-like selectors. The selectors use a simplified path
notation that maps to SPARQL queries internally.

XPath Selector Format:
    "prefix:Type/prefix:property"
    e.g., "org:Organization/org:legalName"

This is translated to a SPARQL query:
    SELECT ?value WHERE { ?s a <expanded_type_uri> . ?s <expanded_property_uri> ?value . }

Supported Prefixes:
    org:   http://www.w3.org/ns/org#
    foaf:  http://xmlns.com/foaf/0.1/
    skos:  http://www.w3.org/2004/02/skos/core#
    rdfs:  http://www.w3.org/2000/01/rdf-schema#
    rdf:   http://www.w3.org/1999/02/22-rdf-syntax-ns#
    dc:    http://purl.org/dc/elements/1.1/
    dct:   http://purl.org/dc/terms/
    schema: http://schema.org/
    vcard: http://www.w3.org/2006/vcard/ns#
    owl:   http://www.w3.org/2002/07/owl#
    xsd:   http://www.w3.org/2001/XMLSchema#
    epo:   http://data.europa.eu/a4g/ontology#
    cccev: https://data.europa.eu/m8g/
    adms:  http://www.w3.org/ns/adms#

Usage:
    from ere.rdf_parser import RDFParser

    parser = RDFParser()
    graph = parser.parse(ttl_content)
    values = parser.extract_property(graph, "org:Organization/org:legalName")
"""

from rdflib import Graph, Literal, Namespace, URIRef
from rdflib.namespace import RDF, RDFS, OWL, XSD, FOAF, SKOS, DC, DCTERMS
import hashlib
import logging
import threading

logger = logging.getLogger(__name__)


# ─── Well-Known Namespace Registry ──────────────────────────────────────────

KNOWN_PREFIXES: dict[str, Namespace] = {
    "rdf": RDF,
    "rdfs": RDFS,
    "owl": OWL,
    "xsd": XSD,
    "foaf": FOAF,
    "skos": SKOS,
    "dc": DC,
    "dct": DCTERMS,
    "org": Namespace("http://www.w3.org/ns/org#"),
    "schema": Namespace("http://schema.org/"),
    "vcard": Namespace("http://www.w3.org/2006/vcard/ns#"),
    # EU eProcurement ontology prefixes
    "epo": Namespace("http://data.europa.eu/a4g/ontology#"),
    "cccev": Namespace("https://data.europa.eu/m8g/"),
    "adms": Namespace("http://www.w3.org/ns/adms#"),
    "locn": Namespace("http://www.w3.org/ns/locn#"),
}


class RDFParseError(Exception):
    """Raised when TTL content cannot be parsed."""

    pass


class RDFParser:
    """Parses RDF/TTL content using rdflib and extracts property values.

    Provides methods to parse Turtle-formatted strings into queryable
    RDF graphs and extract literal property values using simplified
    XPath-like selectors.
    """

    _GRAPH_CACHE_SIZE = 256  # Keep last 256 parsed graphs in memory

    def __init__(self):
        self._graph_cache: dict[str, Graph] = {}
        self._cache_order: list[str] = []
        self._cache_lock = threading.Lock()

    def parse(self, ttl_content: str) -> Graph:
        """Parse a Turtle (TTL) string into an rdflib Graph (with caching).

        Args:
            ttl_content: A string containing valid RDF in Turtle format.

        Returns:
            An rdflib Graph populated with the parsed triples.

        Raises:
            RDFParseError: If the TTL content is malformed or cannot be parsed.
        """
        if not isinstance(ttl_content, str):
            raise RDFParseError(
                f"Expected string content, got {type(ttl_content).__name__}"
            )
        if not ttl_content.strip():
            raise RDFParseError("Empty TTL content cannot be parsed")

        # Check cache
        content_hash = hashlib.sha256(ttl_content.encode("utf-8")).hexdigest()

        with self._cache_lock:
            if content_hash in self._graph_cache:
                return self._graph_cache[content_hash]

        # Parse
        graph = Graph()
        try:
            graph.parse(data=ttl_content, format="turtle")
        except Exception as e:
            raise RDFParseError(
                f"Failed to parse TTL content: {e}"
            ) from e

        # Store in cache
        with self._cache_lock:
            if content_hash not in self._graph_cache:
                if len(self._graph_cache) >= self._GRAPH_CACHE_SIZE:
                    evict_key = self._cache_order.pop(0)
                    self._graph_cache.pop(evict_key, None)
                self._graph_cache[content_hash] = graph
                self._cache_order.append(content_hash)

        logger.info("rdf_parser-parse triples=%d", len(graph))
        return graph

    def extract_property(self, graph: Graph, xpath: str) -> list[str]:
        """Extract literal values matching the XPath-like selector.

        Supports two xpath formats:

        1. Type/property (single hop):
           "org:Organization/epo:hasLegalName"
           → Find subjects with rdf:type org:Organization, get epo:hasLegalName

        2. Property path (multi-hop from typed subject):
           "epo:hasPrimaryContactPoint/cccev:email"
           → From org:Organization subjects, follow epo:hasPrimaryContactPoint
             to an intermediate node, then get cccev:email from that node.

        The parser determines the format by checking if the first segment
        is used as an rdf:type in the graph. If yes, it's format 1.
        If no, it treats the entire xpath as a property path from the main
        entity (the subject with the most triples, typically the Organization).

        Full URIs in angle brackets are also supported.

        Args:
            graph: A parsed rdflib Graph.
            xpath: Simplified path notation selector.

        Returns:
            A list of literal string values (with datatype annotations
            and language tags stripped). Returns an empty list if no
            matches are found.

        Raises:
            ValueError: If the xpath format is invalid.
        """
        if not xpath or "/" not in xpath:
            raise ValueError(
                f"Invalid xpath format '{xpath}': expected 'path/property' notation"
            )

        segments = self._split_xpath_segments(xpath)
        if len(segments) < 2:
            raise ValueError(
                f"Invalid xpath format '{xpath}': need at least two segments"
            )

        expanded_segments = [self._expand_prefixed_name(s) for s in segments]

        # Determine starting subjects:
        # If the first segment is used as rdf:type in the graph, use it as a type filter
        first_uri = expanded_segments[0]
        type_subjects = set(graph.subjects(RDF.type, first_uri))

        if type_subjects:
            # Format 1: first segment is a type, remaining segments are the property path
            start_subjects = type_subjects
            path = expanded_segments[1:]
        else:
            # Format 2: first segment is a property, find the "main" entity
            # (the org:Organization or whatever typed subject exists)
            start_subjects = self._find_main_subjects(graph)
            path = expanded_segments

        # Walk the property path from start subjects
        results: list[str] = []
        current_nodes = start_subjects

        for i, property_uri in enumerate(path):
            next_nodes = set()
            is_last = (i == len(path) - 1)

            for node in current_nodes:
                for obj in graph.objects(node, property_uri):
                    if is_last:
                        # Terminal: collect literal/URI values
                        if isinstance(obj, Literal):
                            results.append(str(obj))
                        elif isinstance(obj, URIRef):
                            results.append(str(obj))
                    else:
                        # Intermediate: follow the link to the next node
                        next_nodes.add(obj)

            if not is_last:
                current_nodes = next_nodes
                if not current_nodes:
                    break  # Path broken, no intermediate nodes found

        logger.info("rdf_parser-extract_property xpath=%s values=%d", xpath, len(results))
        return results

    def _find_main_subjects(self, graph: Graph) -> set:
        """Find the main typed subjects in the graph (entities with rdf:type).

        Returns all subjects that have an rdf:type triple, which typically
        includes the Organization entity being resolved.
        """
        subjects = set()
        for s in graph.subjects(RDF.type, None):
            subjects.add(s)
        return subjects

    def _split_xpath_segments(self, xpath: str) -> list[str]:
        """Split an xpath into its path segments.

        Handles prefixed names (split on '/') and full URIs in angle brackets.
        Supports paths like:
            "org:Organization/epo:hasLegalName"  → ["org:Organization", "epo:hasLegalName"]
            "epo:hasPrimaryContactPoint/cccev:email" → ["epo:hasPrimaryContactPoint", "cccev:email"]
            "<http://...>/<http://...>"  → ["<http://...>", "<http://...>"]

        Returns:
            A list of segment strings.
        """
        segments = []
        remaining = xpath

        while remaining:
            remaining = remaining.lstrip("/")
            if not remaining:
                break

            if remaining.startswith("<"):
                # Full URI in angle brackets — find closing '>'
                close_idx = remaining.index(">")
                segments.append(remaining[:close_idx + 1])
                remaining = remaining[close_idx + 1:]
            else:
                # Prefixed name — split on next '/'
                if "/" in remaining:
                    part, remaining = remaining.split("/", 1)
                    segments.append(part)
                else:
                    segments.append(remaining)
                    remaining = ""

        return segments

    def _expand_prefixed_name(self, name: str) -> URIRef:
        """Expand a prefixed name or full URI to a URIRef.

        Supports:
            - Prefixed names: "org:Organization" -> URIRef("http://www.w3.org/ns/org#Organization")
            - Full URIs in angle brackets: "<http://example.org/Foo>" -> URIRef("http://example.org/Foo")
            - Full URIs without brackets: "http://example.org/Foo" -> URIRef("http://example.org/Foo")

        Args:
            name: A prefixed name or URI string.

        Returns:
            The expanded URIRef.

        Raises:
            ValueError: If the prefix is unknown or the format is invalid.
        """
        name = name.strip()

        # Handle full URIs in angle brackets
        if name.startswith("<") and name.endswith(">"):
            return URIRef(name[1:-1])

        # Handle full URIs without brackets
        if name.startswith("http://") or name.startswith("https://"):
            return URIRef(name)

        # Handle prefixed names
        if ":" not in name:
            raise ValueError(
                f"Invalid name '{name}': expected 'prefix:localname' or a full URI"
            )

        prefix, local_name = name.split(":", 1)
        if prefix not in KNOWN_PREFIXES:
            raise ValueError(
                f"Unknown prefix '{prefix}' in '{name}'. "
                f"Known prefixes: {', '.join(sorted(KNOWN_PREFIXES.keys()))}"
            )

        namespace = KNOWN_PREFIXES[prefix]
        return URIRef(str(namespace) + local_name)
