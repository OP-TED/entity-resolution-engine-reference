# ─────────────────────────────────────────────────────────────────────────────
# Feature: Docker Deployment Smoke Tests
# ─────────────────────────────────────────────────────────────────────────────
# Validates that the ERE Docker image builds correctly, starts as a container,
# connects to Redis, and can process resolution requests end-to-end.
#
# These tests require Docker and Docker Compose to be available on the host.
# They are marked with @docker so they can be run selectively:
#   pytest -m docker
#
# The tests use the full Docker stack (ERE + Redis) to verify the deployment
# pipeline works as expected before shipping to production.
# ─────────────────────────────────────────────────────────────────────────────

@docker
Feature: Docker deployment smoke tests
  As a DevOps engineer deploying the ERE
  I want to verify the Docker image works correctly
  So that I can confidently deploy to production environments

  Background:
    Given the Docker image "ere-prototype:latest" is built
    And the Docker stack is running with Redis

  Scenario: ERE container starts and becomes healthy
    Then the ERE container is running
    And the ERE container logs contain the startup banner
    And the ERE container logs indicate it is waiting for requests

  Scenario: ERE processes a resolution request via Redis
    When a resolution request is published to the Redis request channel
    Then a resolution response appears on the Redis response channel within 10 seconds
    And the response type is "EntityMentionResolutionResponse"
    And the response contains at least 1 candidate cluster

  Scenario: ERE returns an error response for unsupported entity type via Redis
    When a resolution request with unsupported entity type is published to Redis
    Then an error response appears on the Redis response channel within 10 seconds
    And the error response type is "EREErrorResponse"
    And the error response indicates unsupported entity type

  Scenario: ERE container stops gracefully on SIGTERM
    When a SIGTERM signal is sent to the ERE container
    Then the ERE container exits with code 0 within 10 seconds
    And the container logs contain "ERE service stopped"
