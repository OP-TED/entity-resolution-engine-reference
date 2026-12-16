Feature: Advisory constraints (proposed and excluded clusters)
  As the ERS system
  I want to provide clustering hints to the ERE
  So that curator feedback can influence resolution without binding the engine

  Background:
    Given the ERE service is running with default configuration

  Scenario: Proposed cluster ID is used for a new singleton cluster
    Given no clusters exist for entity type "http://www.w3.org/ns/org#Organization"
    When ERS submits a resolution request with a single proposed cluster ID "proposed-cluster-001"
    Then the primary candidate cluster ID is "proposed-cluster-001"
    And the primary candidate has confidence score 1.0

  Scenario: Excluded cluster IDs are not returned as primary candidate
    Given clusters "cluster-A" and "cluster-B" exist with similar content
    When ERS submits a resolution request with excluded cluster IDs containing "cluster-A"
    Then the primary candidate cluster ID is not "cluster-A"

  Scenario: ERE is not obligated to honor proposed clusters when a better match exists
    Given a cluster "existing-cluster" exists with highly similar content to the new entity
    When ERS submits a resolution request with proposed cluster ID "proposed-cluster-002"
    Then the primary candidate may be "existing-cluster" rather than "proposed-cluster-002"
    And the ERE response is valid regardless of whether the proposal was honored
