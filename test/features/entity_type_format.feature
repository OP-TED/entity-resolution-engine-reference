Feature: Entity type format acceptance
  As the ERS system
  I want to submit entity types in either short name or full URI format
  So that both formats are interchangeable per the contract

  Background:
    Given the ERE service is running with default configuration

  Scenario: Resolution request with short name entity_type succeeds
    When ERS submits a format test request for entity "Test Corp" with type "ORGANIZATION"
    Then the ERE responds with exactly 1 candidate
    And the response entity_type is "ORGANIZATION"

  Scenario: Resolution request with full URI entity_type succeeds
    When ERS submits a format test request for entity "Test Corp URI" with type "http://www.w3.org/ns/org#Organization"
    Then the ERE responds with exactly 1 candidate
    And the response entity_type is "ORGANIZATION"

  Scenario: Both formats resolve to the same canonical form
    When ERS submits a format test request for entity "Same Corp" with type "ORGANIZATION"
    And ERS submits a format test request for entity "Same Corp" with type "http://www.w3.org/ns/org#Organization"
    Then both responses have entity_type "ORGANIZATION"
