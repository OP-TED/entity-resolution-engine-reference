# ─────────────────────────────────────────────────────────────────────────────
# Feature: Request Building
# ─────────────────────────────────────────────────────────────────────────────
# Validates that the client constructs well-formed resolution requests
# conforming to the ERS–ERE contract schema.
# ─────────────────────────────────────────────────────────────────────────────

Feature: Resolution request construction
  As a developer testing the ERE
  I want the client to build valid resolution requests
  So that the ERE can process them without schema errors

  Scenario: A basic request is constructed with required fields
    Given entity content "ACME Corporation, London, UK"
    When a resolution request is built with default configuration
    Then the request type is "EntityMentionResolutionRequest"
    And the request has a non-empty ere_request_id
    And the request has a timestamp
    And the entity mention contains the provided content
    And the entity mention has source_id "ere-client"
    And the entity mention has entity_type "http://www.w3.org/ns/org#Organization"
    And the entity mention has content_type "text/turtle"

  Scenario: Custom source_id and entity_type override defaults
    Given entity content "Test Entity"
    When a resolution request is built with source_id "TEDSWS" and entity_type "http://xmlns.com/foaf/0.1/Person"
    Then the entity mention has source_id "TEDSWS"
    And the entity mention has entity_type "http://xmlns.com/foaf/0.1/Person"

  Scenario: Proposed cluster IDs are included when specified
    Given entity content "Entity with proposal"
    When a resolution request is built with proposed cluster IDs "cluster-a" and "cluster-b"
    Then the request contains proposed_cluster_ids with 2 entries
    And proposed_cluster_ids includes "cluster-a"
    And proposed_cluster_ids includes "cluster-b"

  Scenario: Excluded cluster IDs are included when specified
    Given entity content "Entity with exclusions"
    When a resolution request is built with excluded cluster IDs "old-cluster-1"
    Then the request contains excluded_cluster_ids with 1 entry
    And excluded_cluster_ids includes "old-cluster-1"

  Scenario: Request from JSON file is loaded correctly
    Given a JSON file containing a valid EntityMentionResolutionRequest
    When the request is loaded from the file
    Then the loaded request type is "EntityMentionResolutionRequest"
    And the loaded request has ere_request_id "sample-001:01"
