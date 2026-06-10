"""
Unit Tests — Property Extraction Configuration
================================================

Tests for PropertyDefinition, PropertyExtractionConfig, and their integration
with EREConfig and load_config. Validates acceptance of valid configurations
and rejection of invalid ones (missing fields, out-of-range weights, invalid
filter names, duplicate property names).
"""

import pytest
from pydantic import ValidationError

from ere.config import (
    EREConfig,
    PropertyDefinition,
    PropertyExtractionConfig,
    load_config,
)


pytestmark = pytest.mark.unit


# ─── PropertyDefinition Model Tests ─────────────────────────────────────────


class TestPropertyDefinition:
    """Tests for the PropertyDefinition Pydantic model."""

    def test_valid_property_definition(self):
        """A fully valid property definition is accepted."""
        prop = PropertyDefinition(
            name="legal_name",
            xpath="org:Organization/org:legalName",
            weight=2.0,
            filter="lowercase",
        )
        assert prop.name == "legal_name"
        assert prop.xpath == "org:Organization/org:legalName"
        assert prop.weight == 2.0
        assert prop.filters == ["lowercase"]

    def test_all_valid_filters(self):
        """All ten valid filter values are accepted."""
        for filter_name in (
            "uppercase", "lowercase", "trim", "remove_special_characters",
            "strip_company_suffixes", "strip_telephone_chars", "numeric",
            "strip_dots", "strip_spaces", "alphanumeric",
        ):
            prop = PropertyDefinition(
                name="test",
                xpath="test/path",
                weight=1.0,
                filter=filter_name,
            )
            assert prop.filters == [filter_name]

    def test_filter_list_accepted(self):
        """A list of filters is accepted and stored in order."""
        prop = PropertyDefinition(
            name="test",
            xpath="test/path",
            weight=1.0,
            filter=["trim", "lowercase", "remove_special_characters"],
        )
        assert prop.filters == ["trim", "lowercase", "remove_special_characters"]

    def test_weight_at_boundary_max(self):
        """Weight of exactly 10.0 (upper boundary) is accepted."""
        prop = PropertyDefinition(
            name="test", xpath="test/path", weight=10.0, filter="trim"
        )
        assert prop.weight == 10.0

    def test_weight_just_above_zero(self):
        """Weight just above 0.0 is accepted."""
        prop = PropertyDefinition(
            name="test", xpath="test/path", weight=0.01, filter="trim"
        )
        assert prop.weight == 0.01

    def test_weight_zero_rejected(self):
        """Weight of 0.0 is rejected (must be > 0)."""
        with pytest.raises(ValidationError) as exc_info:
            PropertyDefinition(
                name="test", xpath="test/path", weight=0.0, filter="trim"
            )
        assert "weight" in str(exc_info.value).lower()

    def test_weight_negative_rejected(self):
        """Negative weight is rejected."""
        with pytest.raises(ValidationError) as exc_info:
            PropertyDefinition(
                name="test", xpath="test/path", weight=-1.0, filter="trim"
            )
        assert "weight" in str(exc_info.value).lower()

    def test_weight_above_max_rejected(self):
        """Weight above 10.0 is rejected."""
        with pytest.raises(ValidationError) as exc_info:
            PropertyDefinition(
                name="test", xpath="test/path", weight=10.1, filter="trim"
            )
        assert "weight" in str(exc_info.value).lower()

    def test_invalid_filter_rejected(self):
        """An invalid filter name is rejected."""
        with pytest.raises(ValidationError) as exc_info:
            PropertyDefinition(
                name="test", xpath="test/path", weight=1.0, filter="capitalize"
            )
        assert "filter" in str(exc_info.value).lower()

    def test_empty_name_rejected(self):
        """Empty name string is rejected (min_length=1)."""
        with pytest.raises(ValidationError) as exc_info:
            PropertyDefinition(
                name="", xpath="test/path", weight=1.0, filter="trim"
            )
        assert "name" in str(exc_info.value).lower()

    def test_name_too_long_rejected(self):
        """Name exceeding 128 characters is rejected."""
        with pytest.raises(ValidationError) as exc_info:
            PropertyDefinition(
                name="x" * 129, xpath="test/path", weight=1.0, filter="trim"
            )
        assert "name" in str(exc_info.value).lower()

    def test_empty_xpath_rejected(self):
        """Empty xpath string is rejected (min_length=1)."""
        with pytest.raises(ValidationError) as exc_info:
            PropertyDefinition(
                name="test", xpath="", weight=1.0, filter="trim"
            )
        assert "xpath" in str(exc_info.value).lower()

    def test_xpath_too_long_rejected(self):
        """XPath exceeding 512 characters is rejected."""
        with pytest.raises(ValidationError) as exc_info:
            PropertyDefinition(
                name="test", xpath="x" * 513, weight=1.0, filter="trim"
            )
        assert "xpath" in str(exc_info.value).lower()

    def test_missing_name_rejected(self):
        """Missing name field is rejected."""
        with pytest.raises(ValidationError):
            PropertyDefinition(xpath="test/path", weight=1.0, filter="trim")

    def test_missing_xpath_rejected(self):
        """Missing xpath field is rejected."""
        with pytest.raises(ValidationError):
            PropertyDefinition(name="test", weight=1.0, filter="trim")

    def test_missing_weight_rejected(self):
        """Missing weight field is rejected."""
        with pytest.raises(ValidationError):
            PropertyDefinition(name="test", xpath="test/path", filter="trim")

    def test_missing_filter_rejected(self):
        """Missing filter field is rejected."""
        with pytest.raises(ValidationError):
            PropertyDefinition(name="test", xpath="test/path", weight=1.0)


# ─── PropertyExtractionConfig Model Tests ────────────────────────────────────


class TestPropertyExtractionConfig:
    """Tests for the PropertyExtractionConfig model."""

    def test_empty_config_is_valid(self):
        """An empty entity_types dict is valid (fallback behavior)."""
        config = PropertyExtractionConfig(entity_types={})
        assert config.entity_types == {}

    def test_default_factory_produces_empty(self):
        """Default factory produces an empty entity_types dict."""
        config = PropertyExtractionConfig()
        assert config.entity_types == {}

    def test_valid_single_entity_type(self):
        """A valid config with one entity type and multiple properties."""
        config = PropertyExtractionConfig(
            entity_types={
                "http://www.w3.org/ns/org#Organization": [
                    PropertyDefinition(
                        name="legal_name",
                        xpath="org:Organization/org:legalName",
                        weight=2.0,
                        filter="lowercase",
                    ),
                    PropertyDefinition(
                        name="identifier",
                        xpath="org:Organization/org:identifier",
                        weight=3.0,
                        filter="remove_special_characters",
                    ),
                ]
            }
        )
        assert len(config.entity_types["http://www.w3.org/ns/org#Organization"]) == 2

    def test_valid_multiple_entity_types(self):
        """Config with multiple entity types is valid."""
        config = PropertyExtractionConfig(
            entity_types={
                "http://www.w3.org/ns/org#Organization": [
                    PropertyDefinition(
                        name="name", xpath="org:legalName", weight=1.0, filter="trim"
                    ),
                ],
                "http://xmlns.com/foaf/0.1/Person": [
                    PropertyDefinition(
                        name="full_name", xpath="foaf:name", weight=2.0, filter="lowercase"
                    ),
                ],
            }
        )
        assert len(config.entity_types) == 2

    def test_duplicate_property_names_rejected(self):
        """Duplicate property names within the same entity type are rejected."""
        with pytest.raises(ValidationError) as exc_info:
            PropertyExtractionConfig(
                entity_types={
                    "http://www.w3.org/ns/org#Organization": [
                        PropertyDefinition(
                            name="legal_name",
                            xpath="org:legalName",
                            weight=2.0,
                            filter="lowercase",
                        ),
                        PropertyDefinition(
                            name="legal_name",
                            xpath="org:altLabel",
                            weight=1.0,
                            filter="trim",
                        ),
                    ]
                }
            )
        error_text = str(exc_info.value)
        assert "legal_name" in error_text
        assert "Organization" in error_text

    def test_same_name_different_entity_types_allowed(self):
        """Same property name across different entity types is allowed."""
        config = PropertyExtractionConfig(
            entity_types={
                "http://www.w3.org/ns/org#Organization": [
                    PropertyDefinition(
                        name="name", xpath="org:legalName", weight=1.0, filter="trim"
                    ),
                ],
                "http://xmlns.com/foaf/0.1/Person": [
                    PropertyDefinition(
                        name="name", xpath="foaf:name", weight=2.0, filter="lowercase"
                    ),
                ],
            }
        )
        assert len(config.entity_types) == 2

    def test_direct_mapping_format_accepted(self):
        """The YAML direct mapping format (no 'entity_types' wrapper) is accepted."""
        raw_data = {
            "http://www.w3.org/ns/org#Organization": [
                {
                    "name": "legal_name",
                    "xpath": "org:legalName",
                    "weight": 2.0,
                    "filter": "lowercase",
                }
            ]
        }
        config = PropertyExtractionConfig.model_validate(raw_data)
        assert "http://www.w3.org/ns/org#Organization" in config.entity_types


# ─── EREConfig Integration Tests ────────────────────────────────────────────


class TestEREConfigPropertyExtraction:
    """Tests for property_extraction field on EREConfig."""

    def test_default_config_has_empty_property_extraction(self):
        """Default EREConfig has an empty property_extraction section."""
        config = EREConfig()
        assert isinstance(config.property_extraction, PropertyExtractionConfig)
        assert config.property_extraction.entity_types == {}

    def test_load_config_without_property_extraction(self):
        """Loading a config without property_extraction uses empty default."""
        config = load_config(None)
        assert config.property_extraction.entity_types == {}

    def test_load_config_with_property_extraction_yaml(self, tmp_path):
        """Loading a YAML file with property_extraction populates the config."""
        config_file = tmp_path / "with_properties.yaml"
        config_file.write_text("""
property_extraction:
  "http://www.w3.org/ns/org#Organization":
    - name: "legal_name"
      xpath: "org:Organization/org:legalName"
      weight: 2.0
      filter: "lowercase"
    - name: "identifier"
      xpath: "org:Organization/org:identifier"
      weight: 3.0
      filter: "remove_special_characters"
""")
        config = load_config(config_file)
        entity_types = config.property_extraction.entity_types
        assert "http://www.w3.org/ns/org#Organization" in entity_types
        props = entity_types["http://www.w3.org/ns/org#Organization"]
        assert len(props) == 2
        assert props[0].name == "legal_name"
        assert props[0].weight == 2.0
        assert props[0].filters == ["lowercase"]
        assert props[1].name == "identifier"
        assert props[1].weight == 3.0

    def test_load_config_rejects_invalid_weight_in_yaml(self, tmp_path):
        """YAML with out-of-range weight (> 10) is rejected at load time."""
        config_file = tmp_path / "bad_weight.yaml"
        config_file.write_text("""
property_extraction:
  "http://www.w3.org/ns/org#Organization":
    - name: "test"
      xpath: "org:test"
      weight: 15.0
      filter: "trim"
""")
        with pytest.raises(Exception):  # pydantic.ValidationError
            load_config(config_file)

    def test_load_config_rejects_invalid_filter_in_yaml(self, tmp_path):
        """YAML with an invalid filter name is rejected at load time."""
        config_file = tmp_path / "bad_filter.yaml"
        config_file.write_text("""
property_extraction:
  "http://www.w3.org/ns/org#Organization":
    - name: "test"
      xpath: "org:test"
      weight: 1.0
      filter: "capitalize"
""")
        with pytest.raises(Exception):  # pydantic.ValidationError
            load_config(config_file)

    def test_load_config_rejects_missing_name_in_yaml(self, tmp_path):
        """YAML with a missing name field is rejected at load time."""
        config_file = tmp_path / "missing_name.yaml"
        config_file.write_text("""
property_extraction:
  "http://www.w3.org/ns/org#Organization":
    - xpath: "org:test"
      weight: 1.0
      filter: "trim"
""")
        with pytest.raises(Exception):  # pydantic.ValidationError
            load_config(config_file)

    def test_load_config_rejects_duplicate_names_in_yaml(self, tmp_path):
        """YAML with duplicate property names for same entity type is rejected."""
        config_file = tmp_path / "dupe_names.yaml"
        config_file.write_text("""
property_extraction:
  "http://www.w3.org/ns/org#Organization":
    - name: "legal_name"
      xpath: "org:legalName"
      weight: 2.0
      filter: "lowercase"
    - name: "legal_name"
      xpath: "org:altLabel"
      weight: 1.0
      filter: "trim"
""")
        with pytest.raises(Exception):  # pydantic.ValidationError
            load_config(config_file)

    def test_load_full_config_yaml_with_property_extraction(self):
        """The actual ere_config.yaml (with property_extraction added) loads successfully."""
        config = load_config("config/ere_config.yaml")
        assert isinstance(config.property_extraction, PropertyExtractionConfig)
        entity_types = config.property_extraction.entity_types
        assert "http://www.w3.org/ns/org#Organization" in entity_types
        props = entity_types["http://www.w3.org/ns/org#Organization"]
        assert len(props) == 5
        assert props[0].name == "legal_name"
        assert props[1].name == "legal_identifier"
        assert props[2].name == "buyer_legal_type"
        assert props[3].name == "main_activity"
        assert props[4].name == "identifier"
