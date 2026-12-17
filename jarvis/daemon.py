"""Warm jarvis daemon — local IPC so the CLI stays thin and cold-start is cheap."""

from __future__ import annotations

import os
import sys
import threading
from multiprocessing.connection import Client, Listener
from typing import Any

from jarvis.pipeline import compile_prompt

AUTHKEY = b"jarvis-local"


def default_address() -> str | tuple[str, int]:
    """Platform-local IPC endpoint (named pipe on Windows, abstract path elsewhere)."""
    env = os.environ.get("JARVIS_DAEMON_ADDR")
    if env:
        if ":" in env and not env.startswith("\\\\") and not env.startswith("/"):
            host, _, port = env.rpartition(":")
            return (host or "127.0.0.1", int(port))
        return env
    if sys.platform == "win32":
        return r"\\.\pipe\jarvis"
    return "/tmp/jarvis.sock"


class DaemonServer:
    def __init__(self, address: str | tuple[str, int] | None = None) -> None:
        self.address = address or default_address()
        self._stop = threading.Event()
        self.ready = threading.Event()
        self._listener: Listener | None = None

    def serve_forever(self) -> None:
        self._listener = Listener(self.address, authkey=AUTHKEY)
        self.ready.set()
        while not self._stop.is_set():
            try:
                conn = self._listener.accept()
            except (OSError, EOFError):
                break
            try:
                self._handle(conn)
            finally:
                try:
                    conn.close()
                except Exception:
                    pass
        self.ready.clear()

    def _handle(self, conn: Any) -> None:
        try:
            req = conn.recv()
        except (EOFError, OSError):
            return
        if not isinstance(req, dict):
            conn.send({"ok": False, "error": "invalid request"})
            return
        cmd = req.get("cmd")
        if cmd == "ping":
            conn.send({"ok": True, "pong": True})
            return
        if cmd == "shutdown":
            conn.send({"ok": True, "shutdown": True})
            self.shutdown()
            return
        if cmd != "compile":
            conn.send({"ok": False, "error": f"unknown cmd: {cmd}"})
            return
        try:
            result = compile_prompt(
                str(req.get("raw", "")),
                profile=str(req.get("profile", "cli-agent")),
                provider_name=req.get("provider_name"),
                model=req.get("model"),
                force_ai=bool(req.get("force_ai", False)),
                no_ai=bool(req.get("no_ai", False)),
                raw_mode=bool(req.get("raw_mode", False)),
                log=bool(req.get("log", True)),
            )
            conn.send(
                {
                    "ok": True,
                    "final": result.final,
                    "raw": result.raw,
                    "stage1": result.stage1.text,
                    "tokens_in": result.tokens_in,
                    "tokens_out": result.tokens_out,
                    "latency_ms": result.latency_ms,
                    "profile": result.profile,
                    "mode": result.route.mode.value,
                    "stage2": bool(result.stage2),
                    "reason": result.route.reason,
                    "errors": list(result.errors),
                }
            )
        except Exception as exc:
            conn.send({"ok": False, "error": str(exc)})

    def shutdown(self) -> None:
        self._stop.set()
        listener = self._listener
        if listener is None:
            return
        # Unblock accept() with a dummy client connection when possible.
        try:
            Client(self.address, authkey=AUTHKEY).close()
        except Exception:
            pass
        try:
            listener.close()
        except Exception:
            pass


class DaemonClient:
    def __init__(self, address: str | tuple[str, int] | None = None) -> None:
        self.address = address or default_address()

    def _request(self, payload: dict[str, Any]) -> dict[str, Any]:
        with Client(self.address, authkey=AUTHKEY) as conn:
            conn.send(payload)
            resp = conn.recv()
        if not isinstance(resp, dict):
            raise OSError("invalid daemon response")
        return resp

    def ping(self) -> bool:
        try:
            return bool(self._request({"cmd": "ping"}).get("ok"))
        except (OSError, EOFError):
            return False

    def compile(
        self,
        raw: str,
        *,
        profile: str = "cli-agent",
        provider_name: str | None = None,
        model: str | None = None,
        force_ai: bool = False,
        no_ai: bool = False,
        raw_mode: bool = False,
        log: bool = True,
    ) -> dict[str, Any]:
        resp = self._request(
            {
                "cmd": "compile",
                "raw": raw,
                "profile": profile,
                "provider_name": provider_name,
                "model": model,
                "force_ai": force_ai,
                "no_ai": no_ai,
                "raw_mode": raw_mode,
                "log": log,
            }
        )
        if not resp.get("ok"):
            raise OSError(resp.get("error") or "daemon compile failed")
        return resp


def run_daemon(address: str | tuple[str, int] | None = None) -> None:
    server = DaemonServer(address=address)
    print(f"jarvisd listening on {server.address}", file=sys.stderr)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.shutdown()
