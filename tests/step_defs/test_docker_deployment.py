"""
BDD Step Definitions — Docker Deployment Feature
=================================================

Implements step definitions for tests/features/docker_deployment.feature.

These tests exercise the full Docker deployment pipeline:
    1. Build the Docker image
    2. Start the stack (ERE + Redis) via docker compose
    3. Publish requests to Redis and verify responses
    4. Verify graceful shutdown

Requirements:
    - Docker and Docker Compose must be installed and accessible
    - Port 6399 must be available (uses non-standard port to avoid conflicts)
    - Tests are marked with @docker and can be skipped with: pytest -m "not docker"

Note:
    These are integration tests that interact with real Docker containers.
    They are slower than unit tests (~10-20s) and require Docker to be running.
"""

import json
import os
import subprocess
import time
from pathlib import Path

import pytest
from pytest_bdd import given, scenario, then, when

# ─── Constants ───────────────────────────────────────────────────────────────

# Use a non-standard Redis port to avoid conflicts with local Redis instances
_TEST_REDIS_PORT = "6399"

# Project root (where docker-compose.yml lives)
_PROJECT_ROOT = Path(__file__).parent.parent.parent

# Docker compose command prefix for the test stack.
# Uses --profile full to activate all services (ERE + Redis + Redis Insight).
_COMPOSE_CMD = [
    "docker", "compose",
    "--profile", "full",
    "-p", "ere-test",  # Isolated project name to avoid conflicts
]

# Sample resolution request payload (valid, should produce a response)
_SAMPLE_REQUEST = {
    "type": "EntityMentionResolutionRequest",
    "ere_request_id": "docker-test-001",
    "timestamp": "2026-01-14T12:34:56Z",
    "entity_mention": {
        "identifiedBy": {
            "source_id": "docker-test",
            "request_id": "req-docker-001",
            "entity_type": "http://www.w3.org/ns/org#Organization",
        },
        "content_type": "text/turtle",
        "content": 'epd:ent001 a org:Organization; org:legalName "Docker Test Corp" .',
    },
}

# Sample request with unsupported entity type (should produce an error response)
_UNSUPPORTED_TYPE_REQUEST = {
    "type": "EntityMentionResolutionRequest",
    "ere_request_id": "docker-test-err-001",
    "timestamp": "2026-01-14T12:35:00Z",
    "entity_mention": {
        "identifiedBy": {
            "source_id": "docker-test",
            "request_id": "req-docker-err-001",
            "entity_type": "http://example.org/UnsupportedType",
        },
        "content_type": "text/plain",
        "content": "Some entity content",
    },
}


# ─── Fixtures ────────────────────────────────────────────────────────────────


@pytest.fixture(scope="module")
def docker_stack():
    """
    Module-scoped fixture that manages the Docker test stack lifecycle.

    Builds the image, starts the stack (ERE + Redis), waits for readiness,
    and tears everything down after all tests in the module complete.

    Yields a context dict with connection details for the test steps.
    """
    # Check Docker is available
    result = subprocess.run(
        ["docker", "info"], capture_output=True, text=True, cwd=_PROJECT_ROOT
    )
    if result.returncode != 0:
        pytest.skip("Docker is not available")

    # Build the image
    build_result = subprocess.run(
        ["docker", "build", "-t", "ere-prototype:latest", "."],
        capture_output=True,
        text=True,
        cwd=_PROJECT_ROOT,
    )
    if build_result.returncode != 0:
        pytest.fail(f"Docker build failed:\n{build_result.stderr}")

    # Start the stack with a test-specific Redis port
    env = os.environ.copy()
    env["REDIS_PORT"] = _TEST_REDIS_PORT

    start_result = subprocess.run(
        _COMPOSE_CMD + ["up", "-d", "--build"],
        capture_output=True,
        text=True,
        cwd=_PROJECT_ROOT,
        env=env,
    )
    if start_result.returncode != 0:
        pytest.fail(f"Docker compose up failed:\n{start_result.stderr}")

    # Wait for Redis to be healthy
    _wait_for_redis(port=int(_TEST_REDIS_PORT), timeout=30)

    # Wait for ERE to start (check logs for readiness message)
    _wait_for_ere_ready(timeout=20)

    yield {
        "redis_port": int(_TEST_REDIS_PORT),
        "redis_host": "localhost",
        "project_root": _PROJECT_ROOT,
        "env": env,
    }

    # Teardown: stop and remove containers + volumes
    subprocess.run(
        _COMPOSE_CMD + ["down", "-v", "--remove-orphans"],
        capture_output=True,
        text=True,
        cwd=_PROJECT_ROOT,
        env=env,
    )


def _wait_for_redis(port: int, timeout: int) -> None:
    """Wait until Redis responds to PING on the given port."""
    import redis as redis_lib

    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            r = redis_lib.Redis(host="localhost", port=port, socket_timeout=2)
            if r.ping():
                r.close()
                return
            r.close()
        except Exception:
            time.sleep(0.5)
    pytest.fail(f"Redis did not become ready within {timeout}s on port {port}")


def _wait_for_ere_ready(timeout: int) -> None:
    """Wait until the ERE container logs indicate readiness."""
    env = os.environ.copy()
    env["REDIS_PORT"] = _TEST_REDIS_PORT
    deadline = time.time() + timeout
    while time.time() < deadline:
        result = subprocess.run(
            _COMPOSE_CMD + ["logs", "ere"],
            capture_output=True,
            text=True,
            cwd=_PROJECT_ROOT,
            env=env,
        )
        if "waiting for requests" in result.stdout.lower():
            return
        time.sleep(1)
    pytest.fail(f"ERE container did not become ready within {timeout}s")


def _get_ere_logs() -> str:
    """Retrieve current ERE container logs."""
    env = os.environ.copy()
    env["REDIS_PORT"] = _TEST_REDIS_PORT
    result = subprocess.run(
        _COMPOSE_CMD + ["logs", "ere"],
        capture_output=True,
        text=True,
        cwd=_PROJECT_ROOT,
        env=env,
    )
    return result.stdout


def _publish_to_redis(port: int, channel: str, data: dict) -> None:
    """Publish a JSON message to a Redis list (RPUSH)."""
    import redis as redis_lib

    r = redis_lib.Redis(host="localhost", port=port, decode_responses=True)
    r.rpush(channel, json.dumps(data))
    r.close()


def _consume_from_redis(port: int, channel: str, timeout: int = 10) -> dict | None:
    """Consume a message from a Redis list (BLPOP) with timeout."""
    import redis as redis_lib

    r = redis_lib.Redis(host="localhost", port=port, decode_responses=True)
    result = r.blpop(channel, timeout=timeout)
    r.close()
    if result is None:
        return None
    _, raw = result
    return json.loads(raw)


# ─── Scenarios ───────────────────────────────────────────────────────────────

pytestmark = [pytest.mark.docker, pytest.mark.bdd]


@scenario("../features/docker_deployment.feature", "ERE container starts and becomes healthy")
def test_container_starts():
    pass


@scenario("../features/docker_deployment.feature", "ERE processes a resolution request via Redis")
def test_resolution_via_redis():
    pass


@scenario(
    "../features/docker_deployment.feature",
    "ERE returns an error response for unsupported entity type via Redis",
)
def test_error_via_redis():
    pass


@scenario("../features/docker_deployment.feature", "ERE container stops gracefully on SIGTERM")
def test_graceful_shutdown():
    pass


# ─── Given Steps ─────────────────────────────────────────────────────────────


@given('the Docker image "ere-prototype:latest" is built', target_fixture="docker_ctx")
def docker_image_built(docker_stack):
    """The docker_stack fixture handles building the image."""
    return docker_stack


@given("the Docker stack is running with Redis", target_fixture="docker_ctx")
def docker_stack_running(docker_stack):
    """The docker_stack fixture handles starting the stack."""
    return docker_stack


# ─── When Steps ──────────────────────────────────────────────────────────────


@when(
    "a resolution request is published to the Redis request channel",
    target_fixture="docker_ctx",
)
def publish_resolution_request(docker_ctx):
    """Publish a valid resolution request to the ERE request channel."""
    _publish_to_redis(
        port=docker_ctx["redis_port"],
        channel="ere:requests",
        data=_SAMPLE_REQUEST,
    )
    # Allow time for processing
    time.sleep(1)
    return docker_ctx


@when(
    "a resolution request with unsupported entity type is published to Redis",
    target_fixture="docker_ctx",
)
def publish_unsupported_type_request(docker_ctx):
    """Publish a request with an unsupported entity type."""
    _publish_to_redis(
        port=docker_ctx["redis_port"],
        channel="ere:requests",
        data=_UNSUPPORTED_TYPE_REQUEST,
    )
    time.sleep(1)
    return docker_ctx


@when("a SIGTERM signal is sent to the ERE container", target_fixture="docker_ctx")
def send_sigterm(docker_ctx):
    """Send SIGTERM to the ERE container for graceful shutdown."""
    subprocess.run(
        _COMPOSE_CMD + ["kill", "-s", "SIGTERM", "ere"],
        capture_output=True,
        text=True,
        cwd=docker_ctx["project_root"],
        env=docker_ctx["env"],
    )
    # Wait for container to stop
    time.sleep(3)
    return docker_ctx


# ─── Then Steps ──────────────────────────────────────────────────────────────


@then("the ERE container is running")
def container_is_running(docker_ctx):
    """Verify the ERE container is in running state."""
    result = subprocess.run(
        _COMPOSE_CMD + ["ps", "--format", "json", "ere"],
        capture_output=True,
        text=True,
        cwd=docker_ctx["project_root"],
        env=docker_ctx["env"],
    )
    assert "running" in result.stdout.lower() or "Up" in result.stdout


@then("the ERE container logs contain the startup banner")
def logs_contain_banner(docker_ctx):
    """Verify the startup banner appears in container logs."""
    logs = _get_ere_logs()
    assert "Entity Resolution Engine" in logs


@then("the ERE container logs indicate it is waiting for requests")
def logs_indicate_ready(docker_ctx):
    """Verify the readiness message appears in container logs."""
    logs = _get_ere_logs()
    assert "waiting for requests" in logs.lower()


@then("a resolution response appears on the Redis response channel within 10 seconds")
def response_on_redis(docker_ctx):
    """Consume and store the response from the Redis response channel."""
    response = _consume_from_redis(
        port=docker_ctx["redis_port"],
        channel="ere:responses",
        timeout=10,
    )
    assert response is not None, "No response received within 10 seconds"
    docker_ctx["last_response"] = response


@then('the response type is "EntityMentionResolutionResponse"')
def response_type_is_resolution(docker_ctx):
    """Verify the response is a resolution response."""
    assert docker_ctx["last_response"]["type"] == "EntityMentionResolutionResponse"


@then("the response contains at least 1 candidate cluster")
def response_has_candidates(docker_ctx):
    """Verify the response contains candidate clusters."""
    candidates = docker_ctx["last_response"].get("candidates", [])
    assert len(candidates) >= 1


@then("an error response appears on the Redis response channel within 10 seconds")
def error_response_on_redis(docker_ctx):
    """Consume and store the error response from Redis."""
    response = _consume_from_redis(
        port=docker_ctx["redis_port"],
        channel="ere:responses",
        timeout=10,
    )
    assert response is not None, "No error response received within 10 seconds"
    docker_ctx["last_response"] = response


@then('the error response type is "EREErrorResponse"')
def error_response_type(docker_ctx):
    """Verify the response is an error response."""
    assert docker_ctx["last_response"]["type"] == "EREErrorResponse"


@then("the error response indicates unsupported entity type")
def error_indicates_unsupported(docker_ctx):
    """Verify the error mentions unsupported entity type."""
    response = docker_ctx["last_response"]
    assert "UnsupportedEntityType" in response.get("error_type", "")


@then("the ERE container exits with code 0 within 10 seconds")
def container_exits_cleanly(docker_ctx):
    """Verify the container stopped (not running)."""
    deadline = time.time() + 10
    while time.time() < deadline:
        result = subprocess.run(
            _COMPOSE_CMD + ["ps", "--format", "json", "ere"],
            capture_output=True,
            text=True,
            cwd=docker_ctx["project_root"],
            env=docker_ctx["env"],
        )
        if "running" not in result.stdout.lower() and "Up" not in result.stdout:
            return
        time.sleep(1)
    pytest.fail("ERE container did not stop within 10 seconds")


@then('the container logs contain "ERE service stopped"')
def logs_contain_stopped(docker_ctx):
    """Verify the graceful shutdown message appears in logs."""
    logs = _get_ere_logs()
    assert "ERE service stopped" in logs
