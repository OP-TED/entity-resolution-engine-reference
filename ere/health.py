"""
Health Check Server
===================

Minimal HTTP server for liveness/readiness probes.
Runs in a daemon thread alongside the main consumer loop.
"""

import logging
import threading
from http.server import HTTPServer, BaseHTTPRequestHandler

logger = logging.getLogger(__name__)

_healthy = True
_ready = False


def set_ready(ready: bool) -> None:
    """Mark the service as ready (all components initialized)."""
    global _ready
    _ready = ready


def set_healthy(healthy: bool) -> None:
    """Mark the service as healthy/unhealthy."""
    global _healthy
    _healthy = healthy


class _HealthHandler(BaseHTTPRequestHandler):
    """HTTP handler for health check endpoints."""

    def do_GET(self):
        if self.path == "/health/live":
            status = 200 if _healthy else 503
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"status":"ok"}' if _healthy else b'{"status":"unhealthy"}')
        elif self.path == "/health/ready":
            status = 200 if (_healthy and _ready) else 503
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            body = b'{"status":"ready"}' if (_healthy and _ready) else b'{"status":"not_ready"}'
            self.wfile.write(body)
        else:
            self.send_response(404)
            self.end_headers()

    def log_message(self, format, *args):
        """Suppress default HTTP server logging."""
        pass


def start_health_server(port: int = 8081) -> HTTPServer:
    """Start the health check HTTP server in a daemon thread.

    Args:
        port: Port to listen on (default 8081).

    Returns:
        The HTTPServer instance (for shutdown if needed).
    """
    server = HTTPServer(("0.0.0.0", port), _HealthHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True, name="health-server")
    thread.start()
    logger.info("Health check server started on port %d", port)
    return server
