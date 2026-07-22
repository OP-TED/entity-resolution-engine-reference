"""
CLI Module
==========

Click-based command-line interface for the ERE test client.

Features:
    - Interactive entity resolution with configurable parameters
    - Continuous response monitoring via ``listen`` command
    - Connection diagnostics and queue inspection
    - File-based request submission for repeatable testing
    - Advisory constraint support (proposed/excluded cluster IDs)

Commands:
    resolve   — Send a resolution request and wait for the response
    listen    — Continuously monitor the response channel
    status    — Show connection status and queue lengths
    flush     — Clear pending messages from a channel
    send-file — Send a request from a JSON file

Usage:
    ere-client resolve "ACME Corporation, London, UK"
    ere-client listen
    ere-client status
    ere-client send-file samples/sample_request.json

Dependencies:
    - click: Command-line framework chosen for its decorator-based API,
      automatic help generation, and option/argument handling.
    - rich: Console output via ere_client.display module.
    - ere_client.transport: Redis communication layer.
    - ere_client.config: Configuration loading.

Architecture:
    Follows Click's **Group + Command** pattern where ``main`` is the CLI
    group providing shared options (--config), and individual commands
    (resolve, listen, status, flush, send-file) are registered as subcommands.
    Each command creates its own transport instance for clean resource management.
"""

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path

import click
from rich.console import Console

from ere_client.config import load_config
from ere_client.display import (
    console,
    display_request_sent,
    display_response,
    display_status,
)
from ere_client.transport import RedisTransport

# ─── CLI Group ───────────────────────────────────────────────────────────────


@click.group()
@click.option(
    "--config", "-c",
    type=click.Path(exists=False),
    default="config/client_config.yaml",
    help="Path to YAML configuration file.",
)
@click.pass_context
def main(ctx, config):
    """ERE Client — CLI tool for testing the ERE prototype."""
    ctx.ensure_object(dict)
    try:
        ctx.obj["config"] = load_config(config)
    except FileNotFoundError:
        # Fall back to defaults if config file doesn't exist
        ctx.obj["config"] = load_config(None)


# ─── resolve command ─────────────────────────────────────────────────────────


@main.command()
@click.argument("content")
@click.option("--source-id", "-s", default=None, help="Source ID (overrides config default).")
@click.option("--request-id", "-r", default=None, help="Request ID (auto-generated if omitted).")
@click.option("--entity-type", "-t", default=None, help="Entity type URI (overrides config default).")
@click.option("--content-type", "-m", default=None, help="MIME type (overrides config default).")
@click.option("--proposed", "-p", multiple=True, help="Proposed cluster ID (repeatable).")
@click.option("--excluded", "-x", multiple=True, help="Excluded cluster ID (repeatable).")
@click.option("--timeout", "-w", default=None, type=int, help="Response timeout in seconds.")
@click.option("--no-wait", is_flag=True, help="Send request without waiting for response.")
@click.pass_context
def resolve(ctx, content, source_id, request_id, entity_type, content_type, proposed, excluded, timeout, no_wait):
    """
    Send a resolution request to the ERE.

    CONTENT is the entity data to resolve (e.g., RDF/Turtle string or plain text).

    Examples:

        ere-client resolve "ACME Corporation, London, UK"

        ere-client resolve -s TEDSWS -t "http://www.w3.org/ns/org#Organization" "org:legalName 'Test'"

        ere-client resolve --proposed cluster-123 "Some entity content"
    """
    cfg = ctx.obj["config"]

    # Build request
    req_id = request_id or str(uuid.uuid4())[:12]
    ere_request_id = f"{req_id}:01"

    request_data = {
        "type": "EntityMentionResolutionRequest",
        "ere_request_id": ere_request_id,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "entity_mention": {
            "identifiedBy": {
                "source_id": source_id or cfg.defaults.source_id,
                "request_id": req_id,
                "entity_type": entity_type or cfg.defaults.entity_type,
            },
            "content_type": content_type or cfg.defaults.content_type,
            "content": content,
        },
    }

    if proposed:
        request_data["proposed_cluster_ids"] = list(proposed)
    if excluded:
        request_data["excluded_cluster_ids"] = list(excluded)

    # Send
    transport = RedisTransport(cfg.redis)
    try:
        transport.publish_request(request_data)
        display_request_sent(request_data)

        if no_wait:
            console.print("[dim]Request sent (--no-wait: not waiting for response).[/]")
            return

        # Wait for response
        wait_time = timeout or cfg.response.timeout
        console.print(f"[dim]Waiting for response (timeout: {wait_time}s)...[/]")

        response = transport.consume_response(timeout=wait_time)
        if response is None:
            console.print("[bold yellow]⏱ No response received within timeout.[/]")
        else:
            display_response(response)
    finally:
        transport.close()


# ─── listen command ──────────────────────────────────────────────────────────


@main.command()
@click.option("--channel", type=click.Choice(["responses", "requests"]), default="responses",
              help="Which channel to monitor.")
@click.pass_context
def listen(ctx, channel):
    """
    Continuously monitor a Redis channel for messages.

    Displays each message as it arrives. Press Ctrl+C to stop.
    """
    cfg = ctx.obj["config"]
    transport = RedisTransport(cfg.redis)

    channel_name = cfg.redis.response_channel if channel == "responses" else cfg.redis.request_channel
    console.print(f"[bold]Listening on [cyan]{channel_name}[/]... (Ctrl+C to stop)[/]\n")

    try:
        for response in transport.consume_responses_stream(poll_interval=cfg.response.poll_interval):
            display_response(response)
            console.print()  # Blank line between messages
    except KeyboardInterrupt:
        console.print("\n[dim]Stopped listening.[/]")
    finally:
        transport.close()


# ─── status command ──────────────────────────────────────────────────────────


@main.command()
@click.pass_context
def status(ctx):
    """Show connection status and queue lengths."""
    cfg = ctx.obj["config"]
    transport = RedisTransport(cfg.redis)

    try:
        redis_ok = transport.ping()
        req_len = transport.queue_length(cfg.redis.request_channel) if redis_ok else 0
        res_len = transport.queue_length(cfg.redis.response_channel) if redis_ok else 0
        display_status(redis_ok, req_len, res_len, cfg)
    finally:
        transport.close()


# ─── flush command ───────────────────────────────────────────────────────────


@main.command()
@click.option("--channel", type=click.Choice(["requests", "responses", "both"]), default="both",
              help="Which channel(s) to flush.")
@click.confirmation_option(prompt="This will delete all pending messages. Continue?")
@click.pass_context
def flush(ctx, channel):
    """Clear pending messages from Redis channels."""
    cfg = ctx.obj["config"]
    transport = RedisTransport(cfg.redis)

    try:
        if channel in ("requests", "both"):
            count = transport.flush_channel(cfg.redis.request_channel)
            console.print(f"[yellow]Flushed {count} message(s) from {cfg.redis.request_channel}[/]")
        if channel in ("responses", "both"):
            count = transport.flush_channel(cfg.redis.response_channel)
            console.print(f"[yellow]Flushed {count} message(s) from {cfg.redis.response_channel}[/]")
    finally:
        transport.close()


# ─── send-file command ───────────────────────────────────────────────────────


@main.command("send-ttl")
@click.argument("filepath", type=click.Path(exists=True))
@click.option("--source-id", "-s", default=None, help="Source ID (overrides config default).")
@click.option("--request-id", "-r", default=None, help="Request ID (auto-generated if omitted).")
@click.option("--entity-type", "-t", default=None, help="Entity type URI (overrides config default).")
@click.option("--no-wait", is_flag=True, help="Send without waiting for response.")
@click.option("--timeout", "-w", default=None, type=int, help="Response timeout in seconds.")
@click.pass_context
def send_ttl(ctx, filepath, source_id, request_id, entity_type, no_wait, timeout):
    """
    Send an RDF/TTL file as a resolution request.

    FILEPATH is the path to a Turtle (.ttl) file whose content will be
    sent as the entity mention content with content_type "text/turtle".

    Examples:

        ere-client send-ttl samples/org_001.ttl

        ere-client send-ttl -s TEDSWS -t "http://www.w3.org/ns/org#Organization" data/entity.ttl

        ere-client send-ttl --no-wait samples/org_002.ttl
    """
    cfg = ctx.obj["config"]

    # Read TTL content from file
    path = Path(filepath)
    ttl_content = path.read_text(encoding="utf-8")

    if not ttl_content.strip():
        console.print("[bold red]Error:[/] TTL file is empty.")
        raise SystemExit(1)

    # Build request
    req_id = request_id or str(uuid.uuid4())[:12]
    ere_request_id = f"{req_id}:01"

    request_data = {
        "type": "EntityMentionResolutionRequest",
        "ere_request_id": ere_request_id,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "entity_mention": {
            "identifiedBy": {
                "source_id": source_id or cfg.defaults.source_id,
                "request_id": req_id,
                "entity_type": entity_type or cfg.defaults.entity_type,
            },
            "content_type": "text/turtle",
            "content": ttl_content,
        },
    }

    # Send
    transport = RedisTransport(cfg.redis)
    try:
        transport.publish_request(request_data)
        display_request_sent(request_data)

        if no_wait:
            console.print("[dim]Request sent (--no-wait: not waiting for response).[/]")
            return

        # Wait for response
        wait_time = timeout or cfg.response.timeout
        console.print(f"[dim]Waiting for response (timeout: {wait_time}s)...[/]")

        response = transport.consume_response(timeout=wait_time)
        if response is None:
            console.print("[bold yellow]⏱ No response received within timeout.[/]")
        else:
            display_response(response)
    finally:
        transport.close()


# ─── send-file command (JSON) ────────────────────────────────────────────────


@main.command("send-file")
@click.argument("filepath", type=click.Path(exists=True))
@click.option("--no-wait", is_flag=True, help="Send without waiting for response.")
@click.option("--timeout", "-w", default=None, type=int, help="Response timeout in seconds.")
@click.pass_context
def send_file(ctx, filepath, no_wait, timeout):
    """
    Send a resolution request from a JSON file.

    FILEPATH is the path to a JSON file containing a complete
    EntityMentionResolutionRequest payload.
    """
    cfg = ctx.obj["config"]

    # Load request from file
    path = Path(filepath)
    with open(path) as f:
        request_data = json.load(f)

    # Validate it has the expected type
    if request_data.get("type") != "EntityMentionResolutionRequest":
        console.print(f"[bold red]Error:[/] File does not contain an EntityMentionResolutionRequest "
                      f"(found type: '{request_data.get('type', 'missing')}')")
        raise SystemExit(1)

    # Send
    transport = RedisTransport(cfg.redis)
    try:
        transport.publish_request(request_data)
        display_request_sent(request_data)

        if no_wait:
            console.print("[dim]Request sent (--no-wait: not waiting for response).[/]")
            return

        wait_time = timeout or cfg.response.timeout
        console.print(f"[dim]Waiting for response (timeout: {wait_time}s)...[/]")

        response = transport.consume_response(timeout=wait_time)
        if response is None:
            console.print("[bold yellow]⏱ No response received within timeout.[/]")
        else:
            display_response(response)
    finally:
        transport.close()


# ─── Entry point ─────────────────────────────────────────────────────────────

if __name__ == "__main__":
    main()
