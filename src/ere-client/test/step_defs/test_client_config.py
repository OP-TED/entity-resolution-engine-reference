"""
BDD Step Definitions — Client Configuration
============================================

Tests that configuration loading works correctly with defaults,
custom YAML files, and error handling for missing files.
"""

import pytest
from pytest_bdd import given, parsers, scenario, then, when

from ere_client.config import ClientConfig, load_config


def test_password_is_loaded_from_yaml(tmp_path):
    """Redis password should be preserved from the client config file."""
    config_file = tmp_path / "client_config.yaml"
    config_file.write_text("""
redis:
  host: "localhost"
  port: 6380
  password: "changeme"
""")

    config = load_config(config_file)

    assert config.redis.password == "changeme"


# ─── Scenarios ───────────────────────────────────────────────────────────────


@scenario("../features/client_config.feature", "Default configuration is used when no file is specified")
def test_default_config():
    pass


@scenario("../features/client_config.feature", "Configuration is loaded from a YAML file")
def test_custom_config():
    pass


@scenario("../features/client_config.feature", "Missing configuration file raises an error")
def test_missing_config():
    pass


# ─── Shared State ────────────────────────────────────────────────────────────


@pytest.fixture
def ctx():
    """Mutable context for sharing state across steps."""
    return {}


# ─── Given Steps ─────────────────────────────────────────────────────────────


@given(
    parsers.parse('a YAML config file with custom Redis host "{host}" and port {port:d}'),
    target_fixture="ctx",
)
def custom_config_file(tmp_path, host, port, ctx):
    """Create a temporary YAML config file with custom values."""
    config_file = tmp_path / "test_config.yaml"
    config_file.write_text(f"""
redis:
  host: "{host}"
  port: {port}
""")
    ctx["config_path"] = str(config_file)
    return ctx


# ─── When Steps ──────────────────────────────────────────────────────────────


@when("the client loads configuration without a file path", target_fixture="ctx")
def load_default_config(ctx):
    ctx["config"] = load_config(None)
    return ctx


@when("the client loads configuration from that file", target_fixture="ctx")
def load_from_file(ctx):
    ctx["config"] = load_config(ctx["config_path"])
    return ctx


@when("the client attempts to load configuration from a non-existent file", target_fixture="ctx")
def load_missing_file(ctx):
    ctx["error"] = None
    try:
        load_config("/nonexistent/path/config.yaml")
    except FileNotFoundError as e:
        ctx["error"] = e
    return ctx


# ─── Then Steps ──────────────────────────────────────────────────────────────


@then(parsers.parse('the Redis host is "{host}"'))
def redis_host_is(ctx, host):
    assert ctx["config"].redis.host == host


@then(parsers.parse("the Redis port is {port:d}"))
def redis_port_is(ctx, port):
    assert ctx["config"].redis.port == port


@then(parsers.parse('the request channel is "{channel}"'))
def request_channel_is(ctx, channel):
    assert ctx["config"].redis.request_channel == channel


@then(parsers.parse('the response channel is "{channel}"'))
def response_channel_is(ctx, channel):
    assert ctx["config"].redis.response_channel == channel


@then(parsers.parse('the default source_id is "{source_id}"'))
def default_source_id_is(ctx, source_id):
    assert ctx["config"].defaults.source_id == source_id


@then(parsers.parse("the response timeout is {timeout:d} seconds"))
def response_timeout_is(ctx, timeout):
    assert ctx["config"].response.timeout == timeout


@then("a FileNotFoundError is raised")
def file_not_found_raised(ctx):
    assert ctx["error"] is not None
    assert isinstance(ctx["error"], FileNotFoundError)
