"""Tests for the optional local OpenAI-compatible proxy."""

import json
import threading
from http.client import HTTPConnection

from jarvis.proxy import ProxyServer


def _free_port_server() -> ProxyServer:
    # Bind port 0 so the OS picks an ephemeral port.
    return ProxyServer(host="127.0.0.1", port=0, no_ai=True, log_requests=False)


def test_chat_completions_compiles_last_user_message():
    server = _free_port_server()
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        assert server.ready.wait(timeout=2)
        port = server.bound_port
        assert port > 0

        body = {
            "model": "cli-agent",
            "messages": [
                {"role": "system", "content": "You are helpful."},
                {
                    "role": "user",
                    "content": (
                        "hey so the auth thing is broken again, like when the token "
                        "expires it just 401s and doesn't refresh, look at the api client"
                    ),
                },
            ],
        }
        conn = HTTPConnection("127.0.0.1", port, timeout=5)
        conn.request(
            "POST",
            "/v1/chat/completions",
            body=json.dumps(body),
            headers={"Content-Type": "application/json"},
        )
        resp = conn.getresponse()
        payload = json.loads(resp.read().decode("utf-8"))
        conn.close()

        assert resp.status == 200
        assert payload["object"] == "chat.completion"
        assert payload["model"] == "cli-agent"
        content = payload["choices"][0]["message"]["content"]
        assert content
        assert "auth" in content.lower() or "token" in content.lower()
    finally:
        server.shutdown()
        thread.join(timeout=2)


def test_models_endpoint_lists_jarvis():
    server = _free_port_server()
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        assert server.ready.wait(timeout=2)
        conn = HTTPConnection("127.0.0.1", server.bound_port, timeout=5)
        conn.request("GET", "/v1/models")
        resp = conn.getresponse()
        payload = json.loads(resp.read().decode("utf-8"))
        conn.close()
        assert resp.status == 200
        ids = [m["id"] for m in payload["data"]]
        assert "jarvis" in ids
    finally:
        server.shutdown()
        thread.join(timeout=2)


def test_jarvis_model_alias_compiles():
    """model=jarvis (from /v1/models) maps to the default cli-agent profile."""
    server = _free_port_server()
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        assert server.ready.wait(timeout=2)
        body = {
            "model": "jarvis",
            "messages": [
                {"role": "user", "content": "hey so fix the auth token refresh bug"},
            ],
        }
        conn = HTTPConnection("127.0.0.1", server.bound_port, timeout=5)
        conn.request(
            "POST",
            "/v1/chat/completions",
            body=json.dumps(body),
            headers={"Content-Type": "application/json"},
        )
        resp = conn.getresponse()
        payload = json.loads(resp.read().decode("utf-8"))
        conn.close()
        assert resp.status == 200, payload
        content = payload["choices"][0]["message"]["content"]
        assert content
        assert "auth" in content.lower() or "token" in content.lower()
    finally:
        server.shutdown()
        thread.join(timeout=2)


def test_cli_parser_has_proxy_flag():
    from jarvis.cli import build_parser

    parser = build_parser()
    args = parser.parse_args(["--proxy"])
    assert args.proxy is True
