"""
Unit Tests — Entity Type Registry
===================================

Tests bidirectional entity type mapping between short names and full URIs.
"""

import pytest

from ere.entity_types import EntityTypeRegistry, WELL_KNOWN_TYPES


pytestmark = pytest.mark.unit


class TestEntityTypeRegistryConstruction:
    """Tests for building the registry from config entries."""

    def test_build_from_short_names(self):
        registry = EntityTypeRegistry(["ORGANIZATION", "PERSON"])
        assert registry.is_supported("ORGANIZATION")
        assert registry.is_supported("PERSON")

    def test_build_from_full_uris(self):
        registry = EntityTypeRegistry([
            "http://www.w3.org/ns/org#Organization",
            "http://xmlns.com/foaf/0.1/Person",
        ])
        assert registry.is_supported("ORGANIZATION")
        assert registry.is_supported("PERSON")

    def test_build_from_mixed_formats(self):
        registry = EntityTypeRegistry([
            "ORGANIZATION",
            "http://xmlns.com/foaf/0.1/Person",
        ])
        assert registry.is_supported("ORGANIZATION")
        assert registry.is_supported("PERSON")

    def test_unknown_entry_registered_as_is(self):
        """Custom types not in well-known mappings are accepted."""
        registry = EntityTypeRegistry(["CUSTOM_TYPE"])
        assert registry.is_supported("CUSTOM_TYPE")

    def test_procedure_type(self):
        registry = EntityTypeRegistry(["PROCEDURE"])
        assert registry.is_supported("PROCEDURE")
        assert registry.is_supported("http://data.europa.eu/a4g/ontology#Procedure")


class TestNormalize:
    """Tests for the normalize() method."""

    def test_normalize_short_name_returns_itself(self):
        registry = EntityTypeRegistry(["ORGANIZATION"])
        assert registry.normalize("ORGANIZATION") == "ORGANIZATION"

    def test_normalize_full_uri_returns_short_name(self):
        registry = EntityTypeRegistry(["ORGANIZATION"])
        assert registry.normalize("http://www.w3.org/ns/org#Organization") == "ORGANIZATION"

    def test_normalize_person_uri(self):
        registry = EntityTypeRegistry(["PERSON"])
        assert registry.normalize("http://xmlns.com/foaf/0.1/Person") == "PERSON"

    def test_normalize_unsupported_raises_valueerror(self):
        registry = EntityTypeRegistry(["ORGANIZATION"])
        with pytest.raises(ValueError, match="not registered"):
            registry.normalize("UNKNOWN_TYPE")

    def test_normalize_unsupported_uri_raises_valueerror(self):
        registry = EntityTypeRegistry(["ORGANIZATION"])
        with pytest.raises(ValueError):
            registry.normalize("http://example.org/UnknownType")

    def test_normalize_idempotent(self):
        """Normalizing an already-normalized value returns the same result."""
        registry = EntityTypeRegistry(["ORGANIZATION"])
        result = registry.normalize("ORGANIZATION")
        assert registry.normalize(result) == "ORGANIZATION"


class TestToUri:
    """Tests for the to_uri() method."""

    def test_to_uri_organization(self):
        registry = EntityTypeRegistry(["ORGANIZATION"])
        assert registry.to_uri("ORGANIZATION") == "http://www.w3.org/ns/org#Organization"

    def test_to_uri_person(self):
        registry = EntityTypeRegistry(["PERSON"])
        assert registry.to_uri("PERSON") == "http://xmlns.com/foaf/0.1/Person"

    def test_to_uri_unknown_raises_keyerror(self):
        registry = EntityTypeRegistry(["ORGANIZATION"])
        with pytest.raises(KeyError):
            registry.to_uri("NONEXISTENT")


class TestIsSupported:
    """Tests for the is_supported() method."""

    def test_supported_short_name(self):
        registry = EntityTypeRegistry(["ORGANIZATION", "PERSON"])
        assert registry.is_supported("ORGANIZATION") is True
        assert registry.is_supported("PERSON") is True

    def test_supported_full_uri(self):
        registry = EntityTypeRegistry(["ORGANIZATION"])
        assert registry.is_supported("http://www.w3.org/ns/org#Organization") is True

    def test_unsupported_returns_false(self):
        registry = EntityTypeRegistry(["ORGANIZATION"])
        assert registry.is_supported("PROCEDURE") is False
        assert registry.is_supported("http://example.org/Unknown") is False

    def test_not_registered_type_not_supported(self):
        """A well-known type that wasn't registered is not supported."""
        registry = EntityTypeRegistry(["ORGANIZATION"])
        assert registry.is_supported("PERSON") is False


class TestSupportedNames:
    """Tests for listing registered types."""

    def test_supported_short_names(self):
        registry = EntityTypeRegistry(["ORGANIZATION", "PERSON"])
        names = registry.supported_short_names()
        assert "ORGANIZATION" in names
        assert "PERSON" in names

    def test_supported_uris(self):
        registry = EntityTypeRegistry(["ORGANIZATION"])
        uris = registry.supported_uris()
        assert "http://www.w3.org/ns/org#Organization" in uris
