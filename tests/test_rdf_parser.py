"""
Unit Tests — RDF/TTL Parser
============================

Tests for the RDFParser class: parsing valid TTL, extracting properties,
handling missing properties, multi-value extraction, datatype/language tag
stripping, and error cases with malformed input.
"""

import pytest

from ere.rdf_parser import RDFParser, RDFParseError


pytestmark = pytest.mark.unit


# ─── Sample TTL Content ──────────────────────────────────────────────────────

VALID_ORG_TTL = """\
@prefix org: <http://www.w3.org/ns/org#> .
@prefix skos: <http://www.w3.org/2004/02/skos/core#> .
@prefix foaf: <http://xmlns.com/foaf/0.1/> .
@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .

<http://example.org/org/acme>
    a org:Organization ;
    org:legalName "ACME Corporation" ;
    org:identifier "ACM-12345" ;
    skos:altLabel "ACME Corp" , "Acme Inc" .
"""

MULTI_VALUE_TTL = """\
@prefix org: <http://www.w3.org/ns/org#> .
@prefix skos: <http://www.w3.org/2004/02/skos/core#> .

<http://example.org/org/multi>
    a org:Organization ;
    org:legalName "First Name" ;
    skos:altLabel "Beta" , "Alpha" , "Gamma" .
"""

TYPED_LITERAL_TTL = """\
@prefix org: <http://www.w3.org/ns/org#> .
@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .

<http://example.org/org/typed>
    a org:Organization ;
    org:legalName "Typed Corp"^^xsd:string ;
    org:identifier "12345"^^xsd:integer .
"""

LANGUAGE_TAGGED_TTL = """\
@prefix org: <http://www.w3.org/ns/org#> .
@prefix skos: <http://www.w3.org/2004/02/skos/core#> .

<http://example.org/org/lang>
    a org:Organization ;
    org:legalName "English Name"@en ;
    skos:altLabel "Nom Français"@fr , "Deutscher Name"@de .
"""

MALFORMED_TTL = """\
@prefix org: <http://www.w3.org/ns/org#> .
This is not valid turtle at all [[[
"""


# ─── Parser Tests ────────────────────────────────────────────────────────────


class TestRDFParserParse:
    """Tests for RDFParser.parse() method."""

    def setup_method(self):
        self.parser = RDFParser()

    def test_parse_valid_ttl(self):
        """Valid TTL content is parsed into a non-empty graph."""
        graph = self.parser.parse(VALID_ORG_TTL)
        assert len(graph) > 0

    def test_parse_returns_graph_with_expected_triples(self):
        """Parsed graph contains the expected triples."""
        graph = self.parser.parse(VALID_ORG_TTL)
        # The org has legalName, identifier, type, and two altLabels = 5 triples
        assert len(graph) == 5

    def test_parse_empty_string_raises(self):
        """Empty string raises RDFParseError."""
        with pytest.raises(RDFParseError, match="Empty TTL content"):
            self.parser.parse("")

    def test_parse_whitespace_only_raises(self):
        """Whitespace-only string raises RDFParseError."""
        with pytest.raises(RDFParseError, match="Empty TTL content"):
            self.parser.parse("   \n\t  ")

    def test_parse_malformed_ttl_raises(self):
        """Malformed TTL content raises RDFParseError."""
        with pytest.raises(RDFParseError, match="Failed to parse TTL content"):
            self.parser.parse(MALFORMED_TTL)

    def test_parse_non_string_raises(self):
        """Non-string input raises RDFParseError."""
        with pytest.raises(RDFParseError, match="Expected string content"):
            self.parser.parse(12345)  # type: ignore

    def test_parse_minimal_valid_ttl(self):
        """Minimal valid TTL with just a type triple parses successfully."""
        minimal = '@prefix org: <http://www.w3.org/ns/org#> .\n<http://x> a org:Organization .\n'
        graph = self.parser.parse(minimal)
        assert len(graph) == 1


# ─── Property Extraction Tests ───────────────────────────────────────────────


class TestRDFParserExtractProperty:
    """Tests for RDFParser.extract_property() method."""

    def setup_method(self):
        self.parser = RDFParser()
        self.graph = self.parser.parse(VALID_ORG_TTL)

    def test_extract_single_value_property(self):
        """Extracts a single literal value for a property."""
        values = self.parser.extract_property(self.graph, "org:Organization/org:legalName")
        assert values == ["ACME Corporation"]

    def test_extract_multi_value_property(self):
        """Extracts all literal values for a multi-value property."""
        values = self.parser.extract_property(self.graph, "org:Organization/skos:altLabel")
        assert set(values) == {"ACME Corp", "Acme Inc"}

    def test_extract_identifier(self):
        """Extracts identifier property."""
        values = self.parser.extract_property(self.graph, "org:Organization/org:identifier")
        assert values == ["ACM-12345"]

    def test_extract_missing_property_returns_empty(self):
        """A property not present in the graph returns empty list."""
        values = self.parser.extract_property(self.graph, "org:Organization/org:purpose")
        assert values == []

    def test_extract_wrong_type_returns_empty(self):
        """A type not present in the graph returns empty list."""
        values = self.parser.extract_property(self.graph, "foaf:Person/foaf:name")
        assert values == []

    def test_extract_with_full_uri(self):
        """Extraction works with full URIs in angle brackets."""
        values = self.parser.extract_property(
            self.graph,
            "<http://www.w3.org/ns/org#Organization>/<http://www.w3.org/ns/org#legalName>"
        )
        assert values == ["ACME Corporation"]

    def test_extract_invalid_xpath_no_slash(self):
        """XPath without '/' raises ValueError."""
        with pytest.raises(ValueError, match="Invalid xpath format"):
            self.parser.extract_property(self.graph, "org:Organization")

    def test_extract_invalid_xpath_empty(self):
        """Empty xpath raises ValueError."""
        with pytest.raises(ValueError, match="Invalid xpath format"):
            self.parser.extract_property(self.graph, "")

    def test_extract_unknown_prefix_raises(self):
        """Unknown prefix raises ValueError."""
        with pytest.raises(ValueError, match="Unknown prefix"):
            self.parser.extract_property(self.graph, "unknown:Type/unknown:prop")


# ─── Datatype and Language Tag Stripping ─────────────────────────────────────


class TestRDFParserDatatypeStripping:
    """Tests for stripping RDF datatype annotations and language tags."""

    def setup_method(self):
        self.parser = RDFParser()

    def test_typed_literal_stripped(self):
        """Typed literals (^^xsd:string etc.) have datatype stripped."""
        graph = self.parser.parse(TYPED_LITERAL_TTL)
        values = self.parser.extract_property(graph, "org:Organization/org:legalName")
        assert values == ["Typed Corp"]

    def test_integer_typed_literal_as_string(self):
        """Integer-typed literals are returned as their string value."""
        graph = self.parser.parse(TYPED_LITERAL_TTL)
        values = self.parser.extract_property(graph, "org:Organization/org:identifier")
        assert values == ["12345"]

    def test_language_tagged_literal_stripped(self):
        """Language-tagged literals (@en, @fr) have tags stripped."""
        graph = self.parser.parse(LANGUAGE_TAGGED_TTL)
        values = self.parser.extract_property(graph, "org:Organization/org:legalName")
        assert values == ["English Name"]

    def test_multiple_language_tags_all_included(self):
        """All language-tagged values are included regardless of tag."""
        graph = self.parser.parse(LANGUAGE_TAGGED_TTL)
        values = self.parser.extract_property(graph, "org:Organization/skos:altLabel")
        assert set(values) == {"Nom Français", "Deutscher Name"}


# ─── Multi-Value Ordering ────────────────────────────────────────────────────


class TestRDFParserMultiValue:
    """Tests for multi-value property handling."""

    def setup_method(self):
        self.parser = RDFParser()
        self.graph = self.parser.parse(MULTI_VALUE_TTL)

    def test_multi_value_returns_all(self):
        """All values are returned for a multi-value property."""
        values = self.parser.extract_property(self.graph, "org:Organization/skos:altLabel")
        assert len(values) == 3
        assert set(values) == {"Alpha", "Beta", "Gamma"}
