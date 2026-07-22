"""
Traffic Logger Module
=====================

Provides structured, coloured console logging for incoming and outgoing
ERS–ERE messages. Designed for use as a testing/debugging platform where
visibility into message flow is critical.

Features:
    - Colour-coded direction indicators (→ incoming, ← outgoing)
    - Structured summary of message fields
    - Optional full JSON payload dump
    - Content truncation to avoid flooding the console
    - Timing information for request processing duration

Usage:
    from ere.traffic import TrafficLogger
    traffic = TrafficLogger(config.logging)
    traffic.log_incoming(request)
    traffic.log_outgoing(response)
"""

import json
import logging
import time
from typing import Optional

from ere.config import LoggingConfig
from ere.models import (
    EREErrorResponse,
    EREMessage,
    EntityMentionResolutionRequest,
    EntityMentionResolutionResponse,
)

# ─── ANSI Colour Codes ──────────────────────────────────────────────────────

RESET = "\033[0m"
BOLD = "\033[1m"
DIM = "\033[2m"

# Direction colours
INCOMING_COLOR = "\033[1;36m"  # Bold cyan
OUTGOING_COLOR = "\033[1;32m"  # Bold green
ERROR_COLOR = "\033[1;31m"  # Bold red
HEADER_COLOR = "\033[1;35m"  # Bold magenta
SEPARATOR_COLOR = "\033[2;37m"  # Dim white

# Field colours
KEY_COLOR = "\033[0;33m"  # Yellow
VALUE_COLOR = "\033[0;37m"  # White


# ─── Traffic Logger ──────────────────────────────────────────────────────────


class TrafficLogger:
    """
    Structured traffic logger for ERS–ERE message flow.

    Logs incoming requests and outgoing responses with clear visual formatting,
    making it easy to trace message flow when using the ERE as a testing platform.
    """

    def __init__(self, config: LoggingConfig) -> None:
        """
        Initialize the traffic logger.

        Args:
            config: Logging configuration controlling verbosity and truncation.
        """
        self._logger = logging.getLogger("ere.traffic")
        self._log_payloads = config.traffic_log_payloads
        self._max_content_len = config.traffic_log_max_content_length
        self._request_times: dict[str, float] = {}

    def log_incoming(self, request: EntityMentionResolutionRequest) -> None:
        """
        Log an incoming resolution request from ERS.

        Args:
            request: The incoming request message.
        """
        # Record start time for duration tracking
        self._request_times[request.ere_request_id] = time.time()

        # Build the log message
        separator = f"{SEPARATOR_COLOR}{'─' * 72}{RESET}"
        header = (
            f"{INCOMING_COLOR}▶ INCOMING REQUEST{RESET}"
            f"  {DIM}[{request.ere_request_id}]{RESET}"
        )

        entity_id = request.entity_mention.identifier
        triad = f"{entity_id.source_id} / {entity_id.request_id} / {entity_id.entity_type}"

        lines = [
            "",
            separator,
            header,
            separator,
            f"  {KEY_COLOR}type:{RESET}           {VALUE_COLOR}{request.type}{RESET}",
            f"  {KEY_COLOR}ere_request_id:{RESET} {VALUE_COLOR}{request.ere_request_id}{RESET}",
            f"  {KEY_COLOR}entity_triad:{RESET}   {VALUE_COLOR}{triad}{RESET}",
            f"  {KEY_COLOR}content_type:{RESET}   {VALUE_COLOR}{request.entity_mention.content_type}{RESET}",
            f"  {KEY_COLOR}content_size:{RESET}   {VALUE_COLOR}{len(request.entity_mention.content)} chars{RESET}",
        ]

        # Advisory constraints
        if request.proposed_cluster_ids:
            lines.append(
                f"  {KEY_COLOR}proposed_ids:{RESET}   {VALUE_COLOR}{request.proposed_cluster_ids}{RESET}"
            )
        if request.excluded_cluster_ids:
            lines.append(
                f"  {KEY_COLOR}excluded_ids:{RESET}   {VALUE_COLOR}{request.excluded_cluster_ids}{RESET}"
            )

        # Optional payload dump
        if self._log_payloads:
            content_preview = self._truncate(request.entity_mention.content)
            lines.append(f"  {KEY_COLOR}content:{RESET}")
            lines.append(f"    {DIM}{content_preview}{RESET}")

        lines.append(separator)
        lines.append("")

        self._logger.info("\n".join(lines))

    def log_outgoing(self, response: EREMessage) -> None:
        """
        Log an outgoing response to ERS.

        Args:
            response: The outgoing response message (resolution or error).
        """
        # Calculate processing duration
        duration_ms: Optional[float] = None
        if response.ere_request_id in self._request_times:
            start = self._request_times.pop(response.ere_request_id)
            duration_ms = (time.time() - start) * 1000

        separator = f"{SEPARATOR_COLOR}{'─' * 72}{RESET}"

        if isinstance(response, EREErrorResponse):
            self._log_error_response(response, separator, duration_ms)
        elif isinstance(response, EntityMentionResolutionResponse):
            self._log_resolution_response(response, separator, duration_ms)
        else:
            self._log_generic_response(response, separator, duration_ms)

    def _log_resolution_response(
        self,
        response: EntityMentionResolutionResponse,
        separator: str,
        duration_ms: Optional[float],
    ) -> None:
        """Log a successful resolution response."""
        header = (
            f"{OUTGOING_COLOR}◀ OUTGOING RESPONSE{RESET}"
            f"  {DIM}[{response.ere_request_id}]{RESET}"
        )

        duration_str = f"  {DIM}({duration_ms:.1f}ms){RESET}" if duration_ms else ""

        entity_id = response.entity_mention_id
        triad = f"{entity_id.source_id} / {entity_id.request_id} / {entity_id.entity_type}"

        lines = [
            "",
            separator,
            f"{header}{duration_str}",
            separator,
            f"  {KEY_COLOR}type:{RESET}           {VALUE_COLOR}{response.type}{RESET}",
            f"  {KEY_COLOR}ere_request_id:{RESET} {VALUE_COLOR}{response.ere_request_id}{RESET}",
            f"  {KEY_COLOR}entity_triad:{RESET}   {VALUE_COLOR}{triad}{RESET}",
            f"  {KEY_COLOR}candidates:{RESET}     {VALUE_COLOR}{len(response.candidates)} cluster(s){RESET}",
        ]

        # Show candidate details
        for i, candidate in enumerate(response.candidates):
            marker = "★" if i == 0 else "·"
            lines.append(
                f"    {OUTGOING_COLOR}{marker}{RESET} "
                f"{VALUE_COLOR}{candidate.cluster_id[:40]}{RESET}"
                f"  conf={candidate.confidence_score:.3f}"
                f"  sim={candidate.similarity_score:.3f}"
            )

        lines.append(separator)
        lines.append("")

        self._logger.info("\n".join(lines))

    def _log_error_response(
        self,
        response: EREErrorResponse,
        separator: str,
        duration_ms: Optional[float],
    ) -> None:
        """Log an error response."""
        header = (
            f"{ERROR_COLOR}◀ ERROR RESPONSE{RESET}"
            f"  {DIM}[{response.ere_request_id}]{RESET}"
        )

        duration_str = f"  {DIM}({duration_ms:.1f}ms){RESET}" if duration_ms else ""

        lines = [
            "",
            separator,
            f"{header}{duration_str}",
            separator,
            f"  {KEY_COLOR}type:{RESET}           {ERROR_COLOR}{response.type}{RESET}",
            f"  {KEY_COLOR}ere_request_id:{RESET} {VALUE_COLOR}{response.ere_request_id}{RESET}",
            f"  {KEY_COLOR}error_type:{RESET}     {ERROR_COLOR}{response.error_type}{RESET}",
            f"  {KEY_COLOR}error_title:{RESET}    {ERROR_COLOR}{response.error_title or 'N/A'}{RESET}",
        ]

        if response.error_detail:
            lines.append(
                f"  {KEY_COLOR}error_detail:{RESET}   {DIM}{response.error_detail}{RESET}"
            )

        lines.append(separator)
        lines.append("")

        self._logger.warning("\n".join(lines))

    def _log_generic_response(
        self,
        response: EREMessage,
        separator: str,
        duration_ms: Optional[float],
    ) -> None:
        """Log any other response type."""
        header = (
            f"{OUTGOING_COLOR}◀ OUTGOING{RESET}"
            f"  {DIM}[{response.ere_request_id}]{RESET}"
        )
        duration_str = f"  {DIM}({duration_ms:.1f}ms){RESET}" if duration_ms else ""

        lines = [
            "",
            separator,
            f"{header}{duration_str}",
            separator,
            f"  {KEY_COLOR}type:{RESET}           {VALUE_COLOR}{response.type}{RESET}",
            f"  {KEY_COLOR}ere_request_id:{RESET} {VALUE_COLOR}{response.ere_request_id}{RESET}",
            separator,
            "",
        ]

        self._logger.info("\n".join(lines))

    def log_payload_json(self, direction: str, message: EREMessage) -> None:
        """
        Log the full JSON payload of a message at DEBUG level.

        Args:
            direction: "INCOMING" or "OUTGOING".
            message: The message to serialize and log.
        """
        if not self._log_payloads:
            return

        payload = json.dumps(message.model_dump(mode="json"), indent=2, default=str)
        self._logger.debug(
            "%s%s PAYLOAD:%s\n%s",
            HEADER_COLOR,
            direction,
            RESET,
            payload,
        )

    def _truncate(self, text: str) -> str:
        """Truncate text to the configured maximum length."""
        if len(text) <= self._max_content_len:
            return text
        return text[: self._max_content_len] + f"... [{len(text) - self._max_content_len} more chars]"
