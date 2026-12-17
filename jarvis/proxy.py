"""Optional local OpenAI-compatible HTTP proxy for JARVIS.

Exposes /v1/chat/completions and /v1/models endpoints that compile prompts
through the JARVIS pipeline and return the compiled prompt directly when no_ai=True.
"""

from __future__ import annotations

import json
import logging
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any
from urllib.parse import urlparse

from jarvis.cli import compile_prompt
from jarvis.pipeline import compile_prompt as pipeline_compile

logger = logging.getLogger(__name__)


class ProxyHandler(BaseHTTPRequestHandler):
    """Request handler for the proxy server."""

    server: "ProxyServer"

    def log_message(self, format: str, *args: Any) -> None:
        if self.server.log_requests:
            logger.info("%s - %s", self.address_string(), format % args)

    def _send_json(self, status: int, payload: dict) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/v1/models":
            self._send_json(200, {"object": "list", "data": [{"id": "jarvis", "object": "model", "owned_by": "jarvis"}]})
            return
        if parsed.path == "/health":
            self._send_json(200, {"status": "ok"})
            return
        self._send_json(404, {"error": {"message": "Not found", "type": "not_found"}})

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path != "/v1/chat/completions":
            self._send_json(404, {"error": {"message": "Not found", "type": "not_found"}})
            return

        content_length = int(self.headers.get("Content-Length", 0))
        if content_length == 0:
            self._send_json(400, {"error": {"message": "Empty request body", "type": "invalid_request"}})
            return

        try:
            raw = self.rfile.read(content_length)
            body = json.loads(raw.decode("utf-8"))
        except json.JSONDecodeError:
            self._send_json(400, {"error": {"message": "Invalid JSON", "type": "invalid_request"}})
            return

        if not isinstance(body.get("messages"), list) or not body["messages"]:
            self._send_json(400, {"error": {"message": "messages must be a non-empty list", "type": "invalid_request"}})
            return

        # Find the last user message to compile
        user_messages = [m for m in body["messages"] if m.get("role") == "user"]
        if not user_messages:
            self._send_json(400, {"error": {"message": "No user message found", "type": "invalid_request"}})
            return

        last_user = user_messages[-1]
        user_content = last_user.get("content", "")
        if not isinstance(user_content, str):
            self._send_json(400, {"error": {"message": "Last user message content must be string", "type": "invalid_request"}})
            return

        # Compile through JARVIS pipeline
        try:
            result = compile_prompt(
                user_content,
                profile=body.get("model", "cli-agent"),
                store=self.server.store,
            )
        except ValueError as e:
            self._send_json(400, {"error": {"message": str(e), "type": "invalid_request"}})
            return
        except Exception as e:
            logger.exception("Compile error")
            self._send_json(500, {"error": {"message": f"Compile failed: {e}", "type": "server_error"}})
            return

        # Return the compiled prompt as the response
        self._send_json(
            200,
            {
                "id": f"chatcmpl-{int(time.time() * 1000)}",
                "object": "chat.completion",
                "created": int(time.time()),
                "model": body.get("model", "jarvis"),
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": result.final},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
            },
        )


class ProxyServer:
    """OpenAI-compatible HTTP proxy server."""

    def __init__(
        self,
        host: str = "127.0.0.1",
        port: int = 0,
        *,
        no_ai: bool = True,
        no_cache: bool = False,
        store=None,
        log_requests: bool = False,
    ) -> None:
        self.host = host
        self.port = port
        self.no_ai = no_ai
        self.no_cache = no_cache
        self.store = store
        self.log_requests = log_requests
        self.ready = threading.Event()
        self._server: HTTPServer | None = None
        self._thread: threading.Thread | None = None
        self._bound_port: int | None = None

    @property
    def bound_port(self) -> int:
        if self._bound_port is None:
            raise RuntimeError("Server not started")
        return self._bound_port

    def serve_forever(self) -> None:
        self._server = HTTPServer((self.host, self.port), ProxyHandler)
        # Attach config to server so handler can access it
        self._server.no_ai = self.no_ai
        self._server.no_cache = self.no_cache
        self._server.store = self.store
        self._server.log_requests = self.log_requests
        self._bound_port = self._server.server_port
        self.ready.set()
        if self.log_requests:
            logger.info("Proxy server listening on %s:%d", self.host, self._bound_port)
        self._server.serve_forever()

    def shutdown(self) -> None:
        if self._server:
            self._server.shutdown()
            self._server.server_close()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2)

    def start(self) -> None:
        """Start server in background thread."""
        self._thread = threading.Thread(target=self.serve_forever, daemon=True)
        self._thread.start()
        self.ready.wait(timeout=5)
        if not self.ready.is_set():
            raise RuntimeError("Server failed to start")


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    server = ProxyServer(host="127.0.0.1", port=8765, log_requests=True)
    print(f"JARVIS proxy listening on http://{server.host}:{server.port}")
    print("Endpoints: POST /v1/chat/completions, GET /v1/models, GET /health")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down...")
        server.shutdown()