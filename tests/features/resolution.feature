Feature: Entity mention resolution
  As the ERS system
  I want to submit entity mentions for resolution
  So that equivalent entities are grouped into clusters

  Background:
    Given the ERE service is running with default configuration

  Scenario: A new entity mention creates a singleton cluster
    Given no clusters exist for entity type "http://www.w3.org/ns/org#Organization"
    When ERS submits a resolution request for entity "ACME Corp" with type "http://www.w3.org/ns/org#Organization"
    Then the ERE responds with exactly 1 candidate
    And the primary candidate has confidence score 1.0
    And the primary candidate cluster ID is deterministically derived from the entity triad

  Scenario: An equivalent entity mention joins an existing cluster
    Given a cluster exists with representative content "ACME Corporation, London, UK, +44 1234567890"
    When ERS submits a resolution request for entity "ACME Corporation, London, United Kingdom, +44 1234567890"
    Then the ERE responds with at least 1 candidate
    And the primary candidate references the existing cluster

  Scenario: A non-equivalent entity mention creates a new cluster
    Given a cluster exists with representative content "ACME Corporation, London, UK"
    When ERS submits a resolution request for entity "Totally Different Company, Berlin, Germany"
    Then the primary candidate is a newly created singleton cluster
    And the primary candidate cluster ID differs from the existing cluster

  Scenario: Multiple candidates are returned ranked by confidence
    Given multiple clusters exist for entity type "http://www.w3.org/ns/org#Organization"
    When ERS submits a resolution request for an entity similar to multiple clusters
    Then the ERE responds with multiple candidates
    And candidates are ordered by confidence score descending
    And the number of candidates does not exceed the configured maximum
