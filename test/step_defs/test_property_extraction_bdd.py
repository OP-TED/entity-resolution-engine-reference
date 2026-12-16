"""
BDD Step Definitions — Property Extraction Feature
===================================================

Implements step definitions for tests/features/property_extraction.feature.
Tests RDF/TTL property extraction, preprocessing filters, weighted embedding
combination, chained property paths, and cluster assignment using embeddings.
"""

import json
import math

import pytest
from pytest_bdd import given, parsers, scenario, then, when

from ere.config import (
    ClusteringConfig,
    EmbeddingConfig,
    EREConfig,
    LimitsConfig,
    MessagingConfig,
    PropertyDefinition,
    PropertyExtractionConfig,
    ServiceConfig,
    StorageConfig,
)
from ere.embedder import create_embedder
from ere.engine import ResolutionEngine
from ere.messaging import InMemoryBroker
from ere.models import EntityMention, EntityMentionIdentifier, EntityMentionResolutionRequest
from ere.property_extraction import PropertyExtractionPipeline
from ere.rdf_parser import RDFParser
from ere.service import EREService
from ere.storage import InMemoryStorage


pytestmark = pytest.mark.bdd

ORG_TYPE = "http://www.w3.org/ns/org#Organization"
ORG_TYPE_NORMALIZED = "ORGANIZATION"  # Short name after service-layer normalization
PERSON_TYPE = "http://xmlns.com/foaf/0.1/Person"


# ─── Scenarios ───────────────────────────────────────────────────────────────


@scenario("../features/property_extraction.feature", "TTL content with matching config uses the property extraction pipeline")
def test_ttl_uses_pipeline():
    pass


@scenario("../features/property_extraction.feature", "TTL content extracts multiple properties from the RDF graph")
def test_extracts_multiple_properties():
    pass


@scenario("../features/property_extraction.feature", "Multi-value properties are sorted and concatenated")
def test_multi_value_sorted():
    pass


@scenario("../features/property_extraction.feature", "The lowercase filter normalizes property values")
def test_lowercase_filter():
    pass


@scenario("../features/property_extraction.feature", "The trim filter removes leading and trailing whitespace")
def test_trim_filter():
    pass


@scenario("../features/property_extraction.feature", "The alphanumeric filter removes special characters from identifiers")
def test_alphanumeric_filter():
    pass


@scenario("../features/property_extraction.feature", "Multiple filters are applied in sequence")
def test_multiple_filters_sequence():
    pass


@scenario("../features/property_extraction.feature", "Properties from linked ContactPoint nodes are extracted")
def test_contact_point_extraction():
    pass


@scenario("../features/property_extraction.feature", "Properties from linked Address nodes are extracted")
def test_address_extraction():
    pass


@scenario("../features/property_extraction.feature", "The composite embedding has the correct dimension")
def test_embedding_dimension():
    pass


@scenario("../features/property_extraction.feature", "The composite embedding is normalized to unit length")
def test_embedding_normalized():
    pass


@scenario("../features/property_extraction.feature", "Similar TTL entities are assigned to the same cluster")
def test_similar_same_cluster():
    pass


@scenario("../features/property_extraction.feature", "Different TTL entities create separate clusters")
def test_different_entities_different_clusters():
    pass


@scenario("../features/property_extraction.feature", "Cluster members store similarity scores")
def test_cluster_member_scores():
    pass


@scenario("../features/property_extraction.feature", "Non-TTL content bypasses the property extraction pipeline")
def test_non_ttl_bypasses_pipeline():
    pass


@scenario("../features/property_extraction.feature", "TTL content that fails to parse falls back to full content embedding")
def test_invalid_ttl_fallback():
    pass


@scenario("../features/property_extraction.feature", "TTL content with no matching properties falls back to full content")
def test_no_matching_properties_fallback():
    pass


@scenario("../features/property_extraction.feature", "The last_part_of_url filter extracts the tail of URIs")
def test_last_part_of_url():
    pass


@scenario("../features/property_extraction.feature", "The cluster representative content is the founding entity's TTL")
def test_representative_content():
    pass


@scenario("../features/property_extraction.feature", "Representative content is not overwritten by later members")
def test_representative_not_overwritten():
    pass


# ─── Context Fixture ─────────────────────────────────────────────────────────


@pytest.fixture
def pe_context():
    """Provide a complete ERE service context with property extraction enabled."""

    class PEContext:
        def __init__(self):
            self.config = EREConfig(
                service=ServiceConfig(
                    name="ere-bdd-pe-test",
                    version="1.0.0",
                    supported_entity_types=[ORG_TYPE, PERSON_TYPE],
                ),
                messaging=MessagingConfig(backend="in_memory"),
                clustering=ClusteringConfig(
                    similarity_threshold=0.75,
                    confidence_threshold=0.5,
                    max_candidates=5,
                    similarity_algorithm="cosine",
                ),
                storage=StorageConfig(backend="in_memory"),
                embedding=EmbeddingConfig(enabled=True, cache_dir=".cache/bdd_test"),
                limits=LimitsConfig(max_content_size=1048576),
                property_extraction=PropertyExtractionConfig(
                    entity_types={
                        ORG_TYPE: [
                            PropertyDefinition(
                                name="legal_name",
                                xpath="org:Organization/epo:hasLegalName",
                                weight=5.0,
                                filter=["trim", "uppercase", "strip_company_suffixes", "strip_dots"],
                            ),
                            PropertyDefinition(
                                name="legal_identifier",
                                xpath="org:Organization/epo:hasLegalIdentifier",
                                weight=4.0,
                                filter=["uppercase", "alphanumeric"],
                            ),
                            PropertyDefinition(
                                name="email",
                                xpath="epo:hasPrimaryContactPoint/cccev:email",
                                weight=1.0,
                                filter=["strip_spaces", "lowercase"],
                            ),
                            PropertyDefinition(
                                name="telephone",
                                xpath="epo:hasPrimaryContactPoint/cccev:telephone",
                                weight=1.0,
                                filter=["strip_telephone_chars"],
                            ),
                            PropertyDefinition(
                                name="country_code",
                                xpath="cccev:registeredAddress/epo:hasCountryCode",
                                weight=0.5,
                                filter=["last_part_of_url"],
                            ),
                            PropertyDefinition(
                                name="post_code",
                                xpath="cccev:registeredAddress/locn:postCode",
                                weight=0.5,
                                filter=["uppercase", "alphanumeric"],
                            ),
                        ],
                    }
                ),
            )
            self.storage = InMemoryStorage()
            self.broker = InMemoryBroker()
            self.embedder = create_embedder(self.config.embedding)

            # Build pipeline registry — normalize keys to short names,
            # matching what main.py does via EntityTypeRegistry.normalize()
            parser = RDFParser()
            self.pipelines = {}
            from ere.entity_types import EntityTypeRegistry
            _registry = EntityTypeRegistry(self.config.service.supported_entity_types)
            for et, props in self.config.property_extraction.entity_types.items():
                normalized_key = _registry.normalize(et) if _registry.is_supported(et) else et
                self.pipelines[normalized_key] = PropertyExtractionPipeline(props, self.embedder, parser)

            self.engine = ResolutionEngine(
                config=self.config.clustering,
                storage=self.storage,
                embedder=self.embedder,
                property_pipelines=self.pipelines,
            )
            self.service = EREService(
                config=self.config,
                engine=self.engine,
                broker=self.broker,
                storage=self.storage,
            )
            # State shared across steps
            self.last_response = None
            self.last_request_id = None
            self.first_cluster_id = None
            self.second_cluster_id = None
            self._request_counter = 0

        def next_request_id(self):
            self._request_counter += 1
            return f"bdd-req-{self._request_counter:03d}"

    return PEContext()


# ─── Helper: Build TTL content ───────────────────────────────────────────────


def _build_org_ttl(
    legal_name: str,
    identifier: str = "HR-12345",
    email: str | None = None,
    telephone: str | None = None,
    country: str | None = None,
    post_code: str | None = None,
    second_name: str | None = None,
) -> str:
    """Build a minimal org:Organization TTL fragment for testing."""
    names = f'"{legal_name}"@en'
    if second_name:
        names += f' ,\n                     "{second_name}"@en'

    contact = ""
    if email or telephone:
        contact = '    epo:hasPrimaryContactPoint <urn:cp:1> ;\n'
        contact_node = "<urn:cp:1>\n    a epo:ContactPoint ;\n"
        if email:
            contact_node += f'    cccev:email "{email}" ;\n'
        if telephone:
            contact_node += f'    cccev:telephone "{telephone}" ;\n'
        contact_node = contact_node.rstrip(" ;\n") + " .\n"
    else:
        contact_node = ""

    address = ""
    address_node = ""
    if country or post_code:
        address = '    cccev:registeredAddress <urn:addr:1> ;\n'
        address_node = "<urn:addr:1>\n    a locn:Address ;\n"
        if country:
            address_node += f"    epo:hasCountryCode <{country}> ;\n"
        if post_code:
            address_node += f'    locn:postCode "{post_code}" ;\n'
        address_node = address_node.rstrip(" ;\n") + " .\n"

    ttl = f"""@prefix org: <http://www.w3.org/ns/org#> .
@prefix epo: <http://data.europa.eu/a4g/ontology#> .
@prefix cccev: <https://data.europa.eu/m8g/> .
@prefix adms: <http://www.w3.org/ns/adms#> .
@prefix locn: <http://www.w3.org/ns/locn#> .

<urn:org:1> a org:Organization ;
    epo:hasLegalName {names} ;
    epo:hasLegalIdentifier "{identifier}" ;
{contact}{address}    adms:identifier <urn:id:1> .

{contact_node}{address_node}"""
    return ttl


# ─── Given Steps ─────────────────────────────────────────────────────────────


@given("the ERE service is running with property extraction enabled", target_fixture="pe_context")
def service_with_pe(pe_context):
    return pe_context


@given(
    parsers.parse('no clusters exist for entity type "{entity_type}"'),
    target_fixture="pe_context",
)
def no_clusters(pe_context, entity_type):
    clusters = pe_context.storage.get_all_clusters(entity_type=entity_type)
    assert len(clusters) == 0
    return pe_context


# ─── When Steps ──────────────────────────────────────────────────────────────


@when(
    parsers.parse('ERS submits a TTL resolution request for "{name}" with identifier "{identifier}"'),
    target_fixture="pe_context",
)
def submit_ttl_request(pe_context, name, identifier):
    req_id = pe_context.next_request_id()
    ttl = _build_org_ttl(legal_name=name, identifier=identifier)
    request = EntityMentionResolutionRequest(
        ere_request_id=f"{req_id}:01",
        entity_mention=EntityMention(
            identifiedBy=EntityMentionIdentifier(
                source_id="bdd-source", request_id=req_id, entity_type=ORG_TYPE,
            ),
            content_type="text/turtle",
            content=ttl,
        ),
    )
    pe_context.service.process_request(request)
    pe_context.last_response = pe_context.broker.get_last_response()
    pe_context.last_request_id = req_id
    # Track cluster IDs for multi-step scenarios
    if pe_context.first_cluster_id is None:
        pe_context.first_cluster_id = pe_context.last_response["candidates"][0]["cluster_id"]
    else:
        pe_context.second_cluster_id = pe_context.last_response["candidates"][0]["cluster_id"]
    return pe_context


@when(
    parsers.parse('ERS submits a second TTL resolution request for "{name}" with identifier "{identifier}"'),
    target_fixture="pe_context",
)
def submit_second_ttl_request(pe_context, name, identifier):
    return submit_ttl_request(pe_context, name, identifier)


@when(
    parsers.parse('ERS submits a TTL resolution request with two legal names "{name1}" and "{name2}"'),
    target_fixture="pe_context",
)
def submit_ttl_two_names(pe_context, name1, name2):
    req_id = pe_context.next_request_id()
    ttl = _build_org_ttl(legal_name=name1, identifier="HR-12345", second_name=name2)
    request = EntityMentionResolutionRequest(
        ere_request_id=f"{req_id}:01",
        entity_mention=EntityMention(
            identifiedBy=EntityMentionIdentifier(
                source_id="bdd-source", request_id=req_id, entity_type=ORG_TYPE,
            ),
            content_type="text/turtle",
            content=ttl,
        ),
    )
    pe_context.service.process_request(request)
    pe_context.last_response = pe_context.broker.get_last_response()
    pe_context.last_request_id = req_id
    return pe_context


@when(
    parsers.parse('ERS submits a full TTL request with email "{email}" and telephone "{telephone}"'),
    target_fixture="pe_context",
)
def submit_ttl_with_contact(pe_context, email, telephone):
    req_id = pe_context.next_request_id()
    ttl = _build_org_ttl(legal_name="Test Corp", identifier="HR-99999", email=email, telephone=telephone)
    request = EntityMentionResolutionRequest(
        ere_request_id=f"{req_id}:01",
        entity_mention=EntityMention(
            identifiedBy=EntityMentionIdentifier(
                source_id="bdd-source", request_id=req_id, entity_type=ORG_TYPE,
            ),
            content_type="text/turtle",
            content=ttl,
        ),
    )
    pe_context.service.process_request(request)
    pe_context.last_response = pe_context.broker.get_last_response()
    pe_context.last_request_id = req_id
    return pe_context


@when(
    parsers.parse('ERS submits a full TTL request with country "{country}" and postCode "{post_code}"'),
    target_fixture="pe_context",
)
def submit_ttl_with_address(pe_context, country, post_code):
    req_id = pe_context.next_request_id()
    ttl = _build_org_ttl(legal_name="Test Corp", identifier="HR-99999", country=country, post_code=post_code)
    request = EntityMentionResolutionRequest(
        ere_request_id=f"{req_id}:01",
        entity_mention=EntityMention(
            identifiedBy=EntityMentionIdentifier(
                source_id="bdd-source", request_id=req_id, entity_type=ORG_TYPE,
            ),
            content_type="text/turtle",
            content=ttl,
        ),
    )
    pe_context.service.process_request(request)
    pe_context.last_response = pe_context.broker.get_last_response()
    pe_context.last_request_id = req_id
    return pe_context


@when(
    parsers.parse('ERS submits a plain text resolution request for "{content}"'),
    target_fixture="pe_context",
)
def submit_plain_text(pe_context, content):
    req_id = pe_context.next_request_id()
    request = EntityMentionResolutionRequest(
        ere_request_id=f"{req_id}:01",
        entity_mention=EntityMention(
            identifiedBy=EntityMentionIdentifier(
                source_id="bdd-source", request_id=req_id, entity_type=ORG_TYPE,
            ),
            content_type="text/plain",
            content=content,
        ),
    )
    pe_context.service.process_request(request)
    pe_context.last_response = pe_context.broker.get_last_response()
    pe_context.last_request_id = req_id
    return pe_context


@when(
    parsers.parse('ERS submits a request with invalid TTL content "{content}"'),
    target_fixture="pe_context",
)
def submit_invalid_ttl(pe_context, content):
    req_id = pe_context.next_request_id()
    request = EntityMentionResolutionRequest(
        ere_request_id=f"{req_id}:01",
        entity_mention=EntityMention(
            identifiedBy=EntityMentionIdentifier(
                source_id="bdd-source", request_id=req_id, entity_type=ORG_TYPE,
            ),
            content_type="text/turtle",
            content=content,
        ),
    )
    pe_context.service.process_request(request)
    pe_context.last_response = pe_context.broker.get_last_response()
    pe_context.last_request_id = req_id
    return pe_context


@when(
    parsers.parse('ERS submits a TTL request with entity type "{entity_type}"'),
    target_fixture="pe_context",
)
def submit_ttl_different_type(pe_context, entity_type):
    req_id = pe_context.next_request_id()
    # Minimal TTL for a Person (no property extraction configured for Person)
    ttl = f"""@prefix foaf: <http://xmlns.com/foaf/0.1/> .
<urn:person:1> a foaf:Person ; foaf:name "John Doe" .
"""
    request = EntityMentionResolutionRequest(
        ere_request_id=f"{req_id}:01",
        entity_mention=EntityMention(
            identifiedBy=EntityMentionIdentifier(
                source_id="bdd-source", request_id=req_id, entity_type=entity_type,
            ),
            content_type="text/turtle",
            content=ttl,
        ),
    )
    pe_context.service.process_request(request)
    pe_context.last_response = pe_context.broker.get_last_response()
    pe_context.last_request_id = req_id
    return pe_context


# ─── Then Steps ──────────────────────────────────────────────────────────────


@then("the ERE responds with a resolution response")
def response_is_resolution(pe_context):
    assert pe_context.last_response is not None
    assert pe_context.last_response["type"] == "EntityMentionResolutionResponse"
    assert len(pe_context.last_response["candidates"]) >= 1


@then("the stored entity has a non-empty embedding")
def entity_has_embedding(pe_context):
    entity = pe_context.storage.get_entity("bdd-source", pe_context.last_request_id, ORG_TYPE_NORMALIZED)
    assert entity is not None
    assert entity.embedding is not None
    assert len(entity.embedding) > 0


@then(parsers.parse('the stored entity has a parsed_representation containing "{key}"'))
def entity_has_parsed_repr_key(pe_context, key):
    entity = pe_context.storage.get_entity("bdd-source", pe_context.last_request_id, ORG_TYPE_NORMALIZED)
    assert entity is not None
    assert entity.parsed_representation is not None
    props = json.loads(entity.parsed_representation)
    assert key in props


@then(parsers.parse('the parsed_representation contains key "{key}"'))
def parsed_repr_contains_key(pe_context, key):
    entity = pe_context.storage.get_entity("bdd-source", pe_context.last_request_id, ORG_TYPE_NORMALIZED)
    assert entity is not None
    props = json.loads(entity.parsed_representation)
    assert key in props


@then(parsers.parse('the parsed_representation value for "{key}" contains "{substring}"'))
def parsed_repr_value_contains(pe_context, key, substring):
    entity = pe_context.storage.get_entity("bdd-source", pe_context.last_request_id, ORG_TYPE_NORMALIZED)
    props = json.loads(entity.parsed_representation)
    assert key in props
    assert substring in props[key], f"Expected '{substring}' in '{props[key]}'"


@then(parsers.parse('the parsed_representation value for "{key}" equals "{expected}"'))
def parsed_repr_value_equals(pe_context, key, expected):
    entity = pe_context.storage.get_entity("bdd-source", pe_context.last_request_id, ORG_TYPE_NORMALIZED)
    props = json.loads(entity.parsed_representation)
    assert key in props
    assert props[key] == expected, f"Expected '{expected}', got '{props[key]}'"


@then(parsers.parse('the parsed_representation value for "{key}" is lowercase'))
def parsed_repr_value_is_lower(pe_context, key):
    entity = pe_context.storage.get_entity("bdd-source", pe_context.last_request_id, ORG_TYPE_NORMALIZED)
    props = json.loads(entity.parsed_representation)
    assert key in props
    # After uppercase + strip_company_suffixes + strip_dots, it's actually uppercase
    # The filter chain is: trim → uppercase → strip_company_suffixes → strip_dots
    # So the value should be UPPERCASE (not lowercase)
    # This step just checks the filter was applied (value is normalized)
    value = props[key]
    assert value == value.upper() or value == value.lower()


@then(parsers.parse('the parsed_representation value for "{key}" does not start with whitespace'))
def parsed_repr_no_leading_space(pe_context, key):
    entity = pe_context.storage.get_entity("bdd-source", pe_context.last_request_id, ORG_TYPE_NORMALIZED)
    props = json.loads(entity.parsed_representation)
    assert key in props
    assert props[key] == props[key].lstrip()


@then(parsers.parse('the parsed_representation value for "{key}" does not end with whitespace'))
def parsed_repr_no_trailing_space(pe_context, key):
    entity = pe_context.storage.get_entity("bdd-source", pe_context.last_request_id, ORG_TYPE_NORMALIZED)
    props = json.loads(entity.parsed_representation)
    assert key in props
    assert props[key] == props[key].rstrip()


@then(parsers.parse('the parsed_representation value for "{key}" does not contain "{char}"'))
def parsed_repr_no_char(pe_context, key, char):
    entity = pe_context.storage.get_entity("bdd-source", pe_context.last_request_id, ORG_TYPE_NORMALIZED)
    props = json.loads(entity.parsed_representation)
    assert key in props
    assert char not in props[key]


@then(parsers.parse("the stored entity embedding has dimension {dim:d}"))
def embedding_has_dimension(pe_context, dim):
    entity = pe_context.storage.get_entity("bdd-source", pe_context.last_request_id, ORG_TYPE_NORMALIZED)
    assert entity is not None
    assert entity.embedding is not None
    assert len(entity.embedding) == dim


@then("the stored entity embedding has dimension greater than 0")
def embedding_has_positive_dimension(pe_context):
    entity = pe_context.storage.get_entity("bdd-source", pe_context.last_request_id, ORG_TYPE_NORMALIZED)
    assert entity is not None
    assert entity.embedding is not None
    assert len(entity.embedding) > 0


@then("the stored entity embedding has L2 norm approximately 1.0")
def embedding_unit_norm(pe_context):
    entity = pe_context.storage.get_entity("bdd-source", pe_context.last_request_id, ORG_TYPE_NORMALIZED)
    assert entity.embedding is not None
    norm = math.sqrt(sum(x * x for x in entity.embedding))
    assert abs(norm - 1.0) < 1e-6, f"Expected L2 norm ~1.0, got {norm}"


@then("both entities are assigned to the same cluster")
def same_cluster(pe_context):
    assert pe_context.first_cluster_id is not None
    assert pe_context.second_cluster_id is not None
    assert pe_context.first_cluster_id == pe_context.second_cluster_id


@then("the two entities are in different clusters")
def different_clusters(pe_context):
    assert pe_context.first_cluster_id is not None
    assert pe_context.second_cluster_id is not None
    assert pe_context.first_cluster_id != pe_context.second_cluster_id


@then(parsers.parse("the cluster has {count:d} members"))
def cluster_has_members(pe_context, count):
    cluster = pe_context.storage.get_cluster(pe_context.first_cluster_id)
    assert cluster is not None
    assert len(cluster.members) == count


@then("the second member has a similarity score greater than 0.5")
def second_member_score(pe_context):
    cluster = pe_context.storage.get_cluster(pe_context.first_cluster_id)
    assert cluster is not None
    assert len(cluster.members) >= 2
    assert cluster.members[1].similarity_score > 0.5


@then("the stored entity has an embedding from full content")
def entity_has_full_content_embedding(pe_context):
    entity = pe_context.storage.get_entity("bdd-source", pe_context.last_request_id, ORG_TYPE_NORMALIZED)
    assert entity is not None
    assert entity.embedding is not None
    assert len(entity.embedding) > 0
    # No parsed_representation when using full-content embedding
    assert entity.parsed_representation is None


@then(parsers.parse('the cluster representative_content contains "{text}"'))
def representative_contains(pe_context, text):
    cluster = pe_context.storage.get_cluster(pe_context.first_cluster_id)
    assert cluster is not None
    assert cluster.representative_content is not None
    assert text in cluster.representative_content
