# ─────────────────────────────────────────────────────────────────────────────
# Feature: Response Parsing
# ─────────────────────────────────────────────────────────────────────────────
# Validates that the client correctly parses and classifies responses
# received from the ERE response channel.
# ─────────────────────────────────────────────────────────────────────────────

Feature: Response parsing and classification
  As a developer testing the ERE
  I want the client to correctly parse different response types
  So that I can verify ERE behaviour through the client output

  Scenario: A resolution response is parsed correctly
    Given a raw response JSON with type "EntityMentionResolutionResponse" and 2 candidates
    When the response is parsed
    Then the parsed response type is "EntityMentionResolutionResponse"
    And the parsed response has 2 candidates
    And the first candidate has a cluster_id
    And the first candidate has confidence_score between 0 and 1
    And the first candidate has similarity_score between 0 and 1

  Scenario: An error response is parsed correctly
    Given a raw error response JSON with error_type "ere.exceptions.UnsupportedEntityTypeError"
    When the response is parsed
    Then the parsed response type is "EREErrorResponse"
    And the parsed error_type is "ere.exceptions.UnsupportedEntityTypeError"
    And the parsed error_title is present

  Scenario: Response type routing identifies resolution responses
    Given a raw response JSON with type "EntityMentionResolutionResponse" and 1 candidates
    When the response type is classified
    Then it is classified as a resolution response

  Scenario: Response type routing identifies error responses
    Given a raw error response JSON with error_type "SomeError"
    When the response type is classified
    Then it is classified as an error response

  Scenario: Unknown response types are handled gracefully
    Given a raw response JSON with type "UnknownMessageType" and 0 candidates
    When the response type is classified
    Then it is classified as an unknown response
