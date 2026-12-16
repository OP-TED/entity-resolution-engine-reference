Feature: Message contract compliance
  As an ERE implementor
  I want to ensure all messages conform to the ERS–ERE contract schema
  So that ERS can correctly parse and process responses

  Background:
    Given the ERE service is running with default configuration

  Scenario: Resolution response contains all required fields
    When ERS submits a valid resolution request
    Then the response contains field "type" with value "EntityMentionResolutionResponse"
    And the response contains field "ere_request_id" matching the request
    And the response contains field "entity_mention_id" with the request's entity triad
    And the response contains a non-empty "candidates" list
    And the response contains field "timestamp" in ISO-8601 format

  Scenario: Each candidate contains required scoring fields
    When ERS submits a valid resolution request
    Then each candidate in the response contains "cluster_id"
    And each candidate contains "confidence_score" between 0.0 and 1.0
    And each candidate contains "similarity_score" between 0.0 and 1.0

  Scenario: Error response contains all required fields
    When ERS submits a request with unsupported entity type
    Then the error response contains field "type" with value "EREErrorResponse"
    And the error response contains field "ere_request_id" matching the request
    And the error response contains field "error_type"
    And the error response contains field "timestamp" in ISO-8601 format

  Scenario: Type discriminator enables polymorphic deserialization
    When ERS submits a valid resolution request
    Then the response "type" field value matches the concrete message class name
