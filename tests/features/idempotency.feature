Feature: Idempotent resolution requests
  As the ERS system
  I want repeated identical requests to produce the same result
  So that at-least-once delivery semantics are safe

  Background:
    Given the ERE service is running with default configuration

  Scenario: Repeated resolution request returns identical candidates
    Given a resolution request for entity "ACME Corp" has been processed
    When the same resolution request is submitted again
    Then the response contains the same candidates as the first response
    And the candidate ordering is identical

  Scenario: Repeated resolution request with proposed clusters returns identical candidates
    Given a resolution request for entity "ACME Corp" with proposed cluster IDs has been processed
    When the same resolution request with proposed cluster IDs is submitted again
    Then the response contains the same candidates as the first response

  Scenario: Repeated resolution request with excluded clusters returns identical candidates
    Given a resolution request for entity "ACME Corp" with excluded cluster IDs has been processed
    When the same resolution request with excluded cluster IDs is submitted again
    Then the response contains the same candidates as the first response
