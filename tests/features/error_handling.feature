Feature: Error handling and unhappy paths
  As the ERS system
  I want the ERE to respond with proper error messages for invalid requests
  So that I can diagnose and handle failures

  Background:
    Given the ERE service is running with default configuration

  Scenario: Unsupported entity type returns an error response
    When ERS submits a resolution request with unsupported entity type "http://example.org/UnknownType"
    Then the ERE responds with an EREErrorResponse
    And the error type is "ere.exceptions.UnsupportedEntityTypeError"
    And the error title indicates the entity type is not supported
    And no cluster references are included

  Scenario: Empty entity content returns an error response
    When ERS submits a resolution request with empty content
    Then the ERE responds with an EREErrorResponse
    And the error type is "ere.exceptions.MalformedRequestError"
    And the error title indicates the request is malformed

  Scenario: Oversized entity content returns an error response
    When ERS submits a resolution request with content exceeding the size limit
    Then the ERE responds with an EREErrorResponse
    And the error type is "ere.exceptions.ContentTooLargeError"
    And the error title indicates content exceeds the size limit

  Scenario: Error response includes the original request ID for correlation
    When ERS submits any invalid resolution request with ere_request_id "test-error-123"
    Then the ERE responds with an EREErrorResponse
    And the response ere_request_id is "test-error-123"
