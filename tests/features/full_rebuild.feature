Feature: Full rebuild (system reset)
  As the ERS system
  I want to send a FullRebuildRequest to the ERE
  So that all stored data is cleared and the system starts fresh

  Background:
    Given the ERE service is running with default configuration

  Scenario: Full rebuild clears all data and responds with acknowledgment
    Given clusters and entities exist in storage
    When ERS submits a FullRebuildRequest with ere_request_id "rebuild-001"
    Then the ERE responds with a FullRebuildResponse
    And the response ere_request_id is "rebuild-001"
    And the response status is "acknowledged"
    And storage contains no clusters or entities

  Scenario: Full rebuild on empty storage still acknowledges
    Given no clusters exist for entity type "http://www.w3.org/ns/org#Organization"
    When ERS submits a FullRebuildRequest with ere_request_id "rebuild-empty"
    Then the ERE responds with a FullRebuildResponse
    And the response status is "acknowledged"

  Scenario: Consumer loop dispatches FullRebuildRequest correctly
    Given clusters and entities exist in storage
    When a FullRebuildRequest message is enqueued and dispatched
    Then the ERE responds with a FullRebuildResponse
    And storage contains no clusters or entities
