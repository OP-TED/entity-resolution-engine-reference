Feature: RDF/TTL property extraction and weighted embedding
  As the ERE system
  I want to extract properties from RDF/TTL entity mentions and combine weighted embeddings
  So that entity resolution is based on structured properties rather than raw content comparison

  Background:
    Given the ERE service is running with property extraction enabled

  # ─── Property Extraction Pipeline ──────────────────────────────────────────

  Scenario: TTL content with matching config uses the property extraction pipeline
    When ERS submits a TTL resolution request for "ACME Corporation" with identifier "HR-12345"
    Then the ERE responds with a resolution response
    And the stored entity has a non-empty embedding
    And the stored entity has a parsed_representation containing "legal_name"

  Scenario: TTL content extracts multiple properties from the RDF graph
    When ERS submits a TTL resolution request for "ACME Corporation" with identifier "HR-12345"
    Then the parsed_representation contains key "legal_name"
    And the parsed_representation contains key "legal_identifier"

  Scenario: Multi-value properties are sorted and concatenated
    When ERS submits a TTL resolution request with two legal names "Alpha" and "Beta"
    Then the parsed_representation value for "legal_name" contains "ALPHA"
    And the parsed_representation value for "legal_name" contains "BETA"

  # ─── Preprocessing Filters ─────────────────────────────────────────────────

  Scenario: The lowercase filter normalizes property values
    When ERS submits a TTL resolution request for "ACME CORPORATION" with identifier "HR-12345"
    Then the parsed_representation value for "legal_name" is lowercase

  Scenario: The trim filter removes leading and trailing whitespace
    When ERS submits a TTL resolution request for "  Spaces Corp  " with identifier "HR-12345"
    Then the parsed_representation value for "legal_name" does not start with whitespace
    And the parsed_representation value for "legal_name" does not end with whitespace

  Scenario: The alphanumeric filter removes special characters from identifiers
    When ERS submits a TTL resolution request for "Test Corp" with identifier "HR-607.534/888-62"
    Then the parsed_representation value for "legal_identifier" equals "HR60753488862"

  Scenario: Multiple filters are applied in sequence
    When ERS submits a TTL resolution request for "  Test N.V.  " with identifier "HR-12345"
    Then the parsed_representation value for "legal_name" does not contain "."

  # ─── Chained Property Path Traversal ───────────────────────────────────────

  Scenario: Properties from linked ContactPoint nodes are extracted
    When ERS submits a full TTL request with email "test@example.com" and telephone "+31 20 555 1234"
    Then the parsed_representation contains key "email"
    And the parsed_representation contains key "telephone"

  Scenario: Properties from linked Address nodes are extracted
    When ERS submits a full TTL request with country "http://publications.europa.eu/resource/authority/country/NLD" and postCode "1050"
    Then the parsed_representation contains key "country_code"
    And the parsed_representation contains key "post_code"

  # ─── Weighted Vector Combination ───────────────────────────────────────────

  Scenario: The composite embedding has the correct dimension
    When ERS submits a TTL resolution request for "ACME Corporation" with identifier "HR-12345"
    Then the stored entity embedding has dimension greater than 0

  Scenario: The composite embedding is normalized to unit length
    When ERS submits a TTL resolution request for "ACME Corporation" with identifier "HR-12345"
    Then the stored entity embedding has L2 norm approximately 1.0

  # ─── Cluster Assignment with Embeddings ────────────────────────────────────

  Scenario: Similar TTL entities are assigned to the same cluster
    Given no clusters exist for entity type "http://www.w3.org/ns/org#Organization"
    When ERS submits a TTL resolution request for "ENVIRONMENTAL PROTECTION FUND" with identifier "HR-60753488862"
    And ERS submits a second TTL resolution request for "ENVIRONMENTAL PROTECTION FUND" with identifier "HR-60753488862"
    Then both entities are assigned to the same cluster

  Scenario: Different TTL entities create separate clusters
    Given no clusters exist for entity type "http://www.w3.org/ns/org#Organization"
    When ERS submits a TTL resolution request for "ACME Corporation" with identifier "HR-11111111111"
    And ERS submits a second TTL resolution request for "Totally Different Company" with identifier "NL-99999999999"
    Then the two entities are in different clusters

  Scenario: Cluster members store similarity scores
    Given no clusters exist for entity type "http://www.w3.org/ns/org#Organization"
    When ERS submits a TTL resolution request for "ENVIRONMENTAL PROTECTION FUND" with identifier "HR-60753488862"
    And ERS submits a second TTL resolution request for "ENVIRONMENTAL PROTECTION FUND" with identifier "HR-60753488862"
    Then the cluster has 2 members
    And the second member has a similarity score greater than 0.5

  # ─── Fallback Behaviour ────────────────────────────────────────────────────

  Scenario: Non-TTL content bypasses the property extraction pipeline
    When ERS submits a plain text resolution request for "ACME Corporation"
    Then the ERE responds with a resolution response
    And the stored entity has an embedding from full content

  Scenario: TTL content that fails to parse falls back to full content embedding
    When ERS submits a request with invalid TTL content "this is not valid turtle {{{"
    Then the ERE responds with a resolution response
    And the stored entity has a non-empty embedding

  Scenario: TTL content with no matching properties falls back to full content
    When ERS submits a TTL request with entity type "http://xmlns.com/foaf/0.1/Person"
    Then the ERE responds with a resolution response

  # ─── Last Part of URL Filter ───────────────────────────────────────────────

  Scenario: The last_part_of_url filter extracts the tail of URIs
    When ERS submits a full TTL request with country "http://publications.europa.eu/resource/authority/country/HRV" and postCode "10000"
    Then the parsed_representation value for "country_code" equals "HRV"

  # ─── Representative Entity ─────────────────────────────────────────────────

  Scenario: The cluster representative content is the founding entity's TTL
    Given no clusters exist for entity type "http://www.w3.org/ns/org#Organization"
    When ERS submits a TTL resolution request for "FIRST ENTITY" with identifier "HR-00000000001"
    Then the cluster representative_content contains "FIRST ENTITY"

  Scenario: Representative content is not overwritten by later members
    Given no clusters exist for entity type "http://www.w3.org/ns/org#Organization"
    When ERS submits a TTL resolution request for "ENVIRONMENTAL PROTECTION FUND" with identifier "HR-60753488862"
    And ERS submits a second TTL resolution request for "ENVIRONMENTAL PROTECTION FUND" with identifier "HR-60753488862"
    Then the cluster representative_content contains "ENVIRONMENTAL PROTECTION FUND"
