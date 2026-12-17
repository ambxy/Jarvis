"""Tests for the warm jarvis daemon and thin-client IPC."""

import threading
import time
import uuid

from jarvis.daemon import DaemonClient, DaemonServer, default_address


def _pipe_address() -> str:
    return rf"\\.\pipe\jarvis-test-{uuid.uuid4().hex}"


def test_default_address_is_local_only():
    addr = default_address()
    assert isinstance(addr, (str, tuple))
    if isinstance(addr, tuple):
        assert addr[0] in ("127.0.0.1", "localhost")
    else:
        assert addr.startswith("\\\\.\\pipe\\") or addr.startswith("/")


def test_daemon_compile_roundtrip():
    address = _pipe_address()
    server = DaemonServer(address=address)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        for _ in range(50):
            if server.ready.wait(timeout=0.05):
                break
            time.sleep(0.01)
        assert server.ready.is_set(), "daemon never became ready"

        client = DaemonClient(address=address)
        result = client.compile("fix the auth client please", no_ai=True, log=False)
        assert result["ok"] is True
        assert "final" in result
        assert result["final"]
        assert result["tokens_out"] >= 0
    finally:
        server.shutdown()
        thread.join(timeout=2)


def test_daemon_client_raises_when_unreachable():
    client = DaemonClient(address=_pipe_address())
    try:
        client.compile("hello", no_ai=True, log=False)
        assert False, "expected connection failure"
    except OSError:
        pass
