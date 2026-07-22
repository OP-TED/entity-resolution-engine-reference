"""
Display Module
==============

Rich-based terminal output for formatting requests and responses.

Features:
    - Colour-coded panels by message type (cyan=request, green=response, red=error)
    - Structured candidate tables with confidence and similarity scores
    - Status dashboard with connection diagnostics and queue lengths
    - Graceful fallback for unknown message types (raw JSON display)

Provides colour-coded, structured display of:
    - Sent requests (cyan panel with field summary)
    - Resolution responses (green panel with candidate table)
    - Error responses (red panel with error details)
    - Unknown/unexpected responses (yellow panel with raw JSON)
    - Connection status (table with queue lengths)

Usage:
    from ere_client.display import display_response, display_request_sent, console

    display_request_sent(request_data)
    display_response(response_data)

Dependencies:
    - rich: Terminal formatting library chosen for its Panel, Table, and
      Console abstractions that handle terminal width detection and colour
      support automatically.

Architecture:
    Follows the **Dispatcher** pattern: ``display_response`` inspects the
    message ``type`` field and routes to the appropriate formatter function.
    All output goes through the shared ``console`` instance for consistent
    formatting and width detection.
"""

import json

from rich.console import Console
from rich.panel import Panel
from rich.table import Table

# Shared console instance used by all display functions.
# Import this in other modules if you need to print alongside display output.
console = Console()


# ─── Request Display ─────────────────────────────────────────────────────────


def display_request_sent(request: dict) -> None:
    """
    Display a formatted summary of a sent request.

    Shows the key fields from the request in a cyan-bordered panel:
    ere_request_id, entity triad, content type, content size, and
    any advisory constraints (proposed/excluded cluster IDs).

    Args:
        request: The request dictionary that was published to Redis.
    """
    mention = request.get("entity_mention", {})
    triad = mention.get("identifiedBy", {})

    table = Table(show_header=False, box=None, padding=(0, 2))
    table.add_column("Field", style="yellow")
    table.add_column("Value")

    table.add_row("ere_request_id", request.get("ere_request_id", ""))
    table.add_row("source_id", triad.get("source_id", ""))
    table.add_row("request_id", triad.get("request_id", ""))
    table.add_row("entity_type", triad.get("entity_type", ""))
    table.add_row("content_type", mention.get("content_type", ""))
    table.add_row("content_size", f"{len(mention.get('content', ''))} chars")

    # Show advisory constraints if present
    if request.get("proposed_cluster_ids"):
        table.add_row("proposed_ids", str(request["proposed_cluster_ids"]))
    if request.get("excluded_cluster_ids"):
        table.add_row("excluded_ids", str(request["excluded_cluster_ids"]))

    console.print(Panel(table, title="[bold cyan]▶ Request Sent[/]", border_style="cyan"))


# ─── Response Display ────────────────────────────────────────────────────────


def display_resolution_response(response: dict) -> None:
    """
    Display a formatted resolution response with candidate table.

    Shows a green-bordered panel with response metadata, followed by
    a table of candidate clusters ranked by confidence (best first).
    The primary candidate (★) is highlighted in bold green.

    Args:
        response: Parsed EntityMentionResolutionResponse dictionary.
    """
    emi = response.get("entity_mention_id", {})
    candidates = response.get("candidates", [])

    # Header info panel
    header = Table(show_header=False, box=None, padding=(0, 2))
    header.add_column("Field", style="yellow")
    header.add_column("Value")
    header.add_row("ere_request_id", response.get("ere_request_id", ""))
    header.add_row(
        "entity_triad",
        f"{emi.get('source_id')} / {emi.get('request_id')} / {emi.get('entity_type')}",
    )
    header.add_row("timestamp", str(response.get("timestamp", "")))
    header.add_row("candidates", str(len(candidates)))

    console.print(Panel(header, title="[bold green]◀ Resolution Response[/]", border_style="green"))

    # Candidates table (only if there are candidates)
    if candidates:
        ctable = Table(title="Candidates (best first)")
        ctable.add_column("#", style="dim", width=3)
        ctable.add_column("Cluster ID", style="bold")
        ctable.add_column("Confidence", justify="right")
        ctable.add_column("Similarity", justify="right")

        for i, c in enumerate(candidates):
            # Star marker for the primary candidate, numbers for the rest
            marker = "★" if i == 0 else str(i + 1)
            style = "bold green" if i == 0 else ""
            ctable.add_row(
                marker,
                c.get("cluster_id", "")[:50],
                f"{c.get('confidence_score', 0):.4f}",
                f"{c.get('similarity_score', 0):.4f}",
                style=style,
            )

        console.print(ctable)


def display_error_response(response: dict) -> None:
    """
    Display a formatted error response.

    Shows a red-bordered panel with error type, title, detail, and timestamp.
    Used when the ERE returns an EREErrorResponse.

    Args:
        response: Parsed EREErrorResponse dictionary.
    """
    table = Table(show_header=False, box=None, padding=(0, 2))
    table.add_column("Field", style="yellow")
    table.add_column("Value")

    table.add_row("ere_request_id", response.get("ere_request_id", ""))
    table.add_row("error_type", response.get("error_type", ""))
    table.add_row("error_title", response.get("error_title", "N/A"))
    table.add_row("error_detail", response.get("error_detail", "N/A"))
    table.add_row("timestamp", str(response.get("timestamp", "")))

    console.print(Panel(table, title="[bold red]◀ Error Response[/]", border_style="red"))


def display_unknown_response(response: dict) -> None:
    """
    Display a response with an unrecognized type.

    Falls back to raw JSON dump in a yellow-bordered panel.
    This handles unexpected message types gracefully.

    Args:
        response: Any parsed response dictionary with an unknown `type` field.
    """
    console.print(
        Panel(
            json.dumps(response, indent=2, default=str),
            title=f"[bold yellow]◀ Unknown Response ({response.get('type', '?')})[/]",
            border_style="yellow",
        )
    )


def display_response(response: dict) -> None:
    """
    Route a response to the appropriate display function based on its type.

    This is the main entry point for displaying any response from the ERE.
    It inspects the `type` field and delegates to the correct formatter.

    Args:
        response: Parsed response dictionary from the ERE response channel.
    """
    msg_type = response.get("type", "")
    if msg_type == "EntityMentionResolutionResponse":
        display_resolution_response(response)
    elif msg_type == "EREErrorResponse":
        display_error_response(response)
    else:
        display_unknown_response(response)


# ─── Status Display ──────────────────────────────────────────────────────────


def display_status(redis_ok: bool, request_queue_len: int, response_queue_len: int, config) -> None:
    """
    Display connection status and queue lengths.

    Shows a table with Redis connectivity, host info, channel names,
    and the number of pending messages in each queue.

    Args:
        redis_ok: Whether Redis responded to PING.
        request_queue_len: Number of messages in the request channel.
        response_queue_len: Number of messages in the response channel.
        config: Client configuration (for displaying host/channel info).
    """
    table = Table(title="ERE Client Status", show_header=False)
    table.add_column("Property", style="yellow")
    table.add_column("Value")

    status = "[bold green]Connected[/]" if redis_ok else "[bold red]Disconnected[/]"
    table.add_row("Redis", status)
    table.add_row("Host", f"{config.redis.host}:{config.redis.port}/{config.redis.db}")
    table.add_row("Request channel", config.redis.request_channel)
    table.add_row("Response channel", config.redis.response_channel)
    table.add_row("Pending requests", str(request_queue_len))
    table.add_row("Pending responses", str(response_queue_len))

    console.print(table)
