# ─────────────────────────────────────────────────────────────────────────────
# Feature: Client Configuration
# ─────────────────────────────────────────────────────────────────────────────
# Validates that the client loads, validates, and applies configuration
# correctly from YAML files and defaults.
# ─────────────────────────────────────────────────────────────────────────────

Feature: Client configuration loading
  As a developer using the ERE client
  I want configuration to be loaded from YAML files with sensible defaults
  So that I can customise behaviour without code changes

  Scenario: Default configuration is used when no file is specified
    When the client loads configuration without a file path
    Then the Redis host is "localhost"
    And the Redis port is 6379
    And the request channel is "ere:requests"
    And the response channel is "ere:responses"
    And the default source_id is "ere-client"
    And the response timeout is 30 seconds

  Scenario: Configuration is loaded from a YAML file
    Given a YAML config file with custom Redis host "redis.example.com" and port 6380
    When the client loads configuration from that file
    Then the Redis host is "redis.example.com"
    And the Redis port is 6380

  Scenario: Missing configuration file raises an error
    When the client attempts to load configuration from a non-existent file
    Then a FileNotFoundError is raised
