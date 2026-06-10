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
import logging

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

    def parse(self, ttl_content: str) -> Graph:
        """Parse a Turtle (TTL) string into an rdflib Graph.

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

        graph = Graph()
        try:
            graph.parse(data=ttl_content, format="turtle")
        except Exception as e:
            raise RDFParseError(
                f"Failed to parse TTL content: {e}"
            ) from e

        logger.info("rdf_parser-parse triples=%d", len(graph))
        return graph

    def extract_property(self, graph: Graph, xpath: str) -> list[str]:
        """Extract literal values matching the XPath-like selector.

        The xpath format is "prefix:Type/prefix:property" which maps to:
            SELECT ?value WHERE {
                ?s a <expanded_type_uri> .
                ?s <expanded_property_uri> ?value .
            }

        Full URIs enclosed in angle brackets are also supported:
            "<http://example.org/Type>/<http://example.org/prop>"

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
                f"Invalid xpath format '{xpath}': expected 'type/property' notation"
            )

        type_part, property_part = self._split_xpath(xpath)
        type_uri = self._expand_prefixed_name(type_part)
        property_uri = self._expand_prefixed_name(property_part)

        # Query for all literal values matching the pattern
        results: list[str] = []
        for subject in graph.subjects(RDF.type, type_uri):
            for obj in graph.objects(subject, property_uri):
                # Extract the string value, stripping datatype and language tags
                if isinstance(obj, Literal):
                    results.append(str(obj))
                elif isinstance(obj, URIRef):
                    results.append(str(obj))

        logger.info("rdf_parser-extract_property xpath=%s values=%d", xpath, len(results))
        return results

    def _split_xpath(self, xpath: str) -> tuple[str, str]:
        """Split an xpath selector into type and property parts.

        Handles both prefixed names (split on '/') and full URIs in angle
        brackets (where '/' appears inside the URI and must not be used
        as the separator).

        Args:
            xpath: The full xpath selector string.

        Returns:
            A tuple of (type_part, property_part).

        Raises:
            ValueError: If the xpath cannot be split into two parts.
        """
        # If both parts use angle brackets: "<uri>/<uri>"
        if xpath.startswith("<"):
            # Find the closing '>' of the first URI
            close_idx = xpath.index(">")
            # The separator '/' should be right after '>'
            separator_idx = close_idx + 1
            if separator_idx >= len(xpath) or xpath[separator_idx] != "/":
                raise ValueError(
                    f"Invalid xpath format '{xpath}': expected '/' after closing '>'"
                )
            return xpath[:separator_idx], xpath[separator_idx + 1:]

        # For prefixed names: "prefix:Type/prefix:property"
        parts = xpath.split("/", 1)
        if len(parts) != 2 or not parts[0] or not parts[1]:
            raise ValueError(
                f"Invalid xpath format '{xpath}': expected 'type/property' notation"
            )
        return parts[0], parts[1]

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
