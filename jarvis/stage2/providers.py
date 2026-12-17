"""LLM backend for Stage 2 and interactive mode: local Ollama only."""

from __future__ import annotations

import json
import os
import re
from collections.abc import Iterator
from typing import Any, Protocol

import httpx

from jarvis.ir import IR_JSON_SCHEMA, CompiledIR
from jarvis.stage2.prompts import build_messages

DEFAULT_MODEL = "gemma4:e4b"
DEFAULT_OLLAMA_URL = "http://127.0.0.1:11434"


class Stage2Provider(Protocol):
    name: str

    def compile(self, stage1_text: str) -> CompiledIR: ...


class OllamaError(RuntimeError):
    """Actionable error when local Ollama fails."""


def _extract_json(text: str) -> dict[str, Any]:
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"\{[\s\S]*\}", text)
        if not m:
            raise
        return json.loads(m.group(0))


def _raise_friendly_http_error(
    exc: Exception, base_url: str, model: str
) -> None:
    if isinstance(exc, httpx.ConnectError):
        raise OllamaError(
            f"Cannot connect to Ollama at {base_url}. "
            "Start it with `ollama serve` or launch the Ollama app."
        ) from exc
    if isinstance(exc, httpx.TimeoutException):
        raise OllamaError(
            f"Ollama timed out waiting for `{model}` at {base_url}."
        ) from exc
    if isinstance(exc, httpx.HTTPStatusError):
        status = exc.response.status_code
        body = exc.response.text
        if status == 404 or "not found" in body.lower():
            raise OllamaError(
                f"Ollama model `{model}` not found. Run `ollama pull {model}`."
            ) from exc
        raise OllamaError(f"Ollama HTTP {status}: {body[:200]}") from exc


class OllamaProvider:
    """Local Ollama chat API with JSON format constraint and streaming support."""

    name = "ollama"

    def __init__(
        self,
        model: str | None = None,
        base_url: str | None = None,
        timeout: float = 120.0,
    ) -> None:
        self.model = model or os.environ.get("JARVIS_OLLAMA_MODEL", DEFAULT_MODEL)
        self.base_url = (
            base_url or os.environ.get("JARVIS_OLLAMA_URL", DEFAULT_OLLAMA_URL)
        ).rstrip("/")
        self.timeout = timeout

    def _post_chat(self, payload: dict[str, Any]) -> dict[str, Any]:
        try:
            with httpx.Client(timeout=self.timeout) as client:
                r = client.post(f"{self.base_url}/api/chat", json=payload)
                if r.status_code == 400 and "think" in payload:
                    # Older Ollama or models that reject the `think` field
                    fallback = {k: v for k, v in payload.items() if k != "think"}
                    r = client.post(f"{self.base_url}/api/chat", json=fallback)
                r.raise_for_status()
                return r.json()
        except (httpx.ConnectError, httpx.TimeoutException, httpx.HTTPStatusError) as exc:
            _raise_friendly_http_error(exc, self.base_url, self.model)
            raise  # unreachable

    def compile(self, stage1_text: str) -> CompiledIR:
        messages = build_messages(stage1_text)
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "think": False,
            "format": IR_JSON_SCHEMA,
            "options": {"temperature": 0, "num_predict": 400},
            "keep_alive": os.environ.get("JARVIS_OLLAMA_KEEP_ALIVE", "30m"),
        }
        data = self._post_chat(payload)
        content = data.get("message", {}).get("content", "")
        return CompiledIR.model_validate(_extract_json(content))

    def chat_stream(
        self,
        messages: list[dict[str, str]],
        *,
        temperature: float = 0.4,
        num_predict: int = 800,
    ) -> Iterator[str]:
        """Yield assistant text tokens incrementally from local Ollama."""
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "stream": True,
            "think": False,
            "options": {"temperature": temperature, "num_predict": num_predict},
            "keep_alive": os.environ.get("JARVIS_OLLAMA_KEEP_ALIVE", "30m"),
        }
        try:
            with httpx.Client(timeout=self.timeout) as client:
                with client.stream(
                    "POST", f"{self.base_url}/api/chat", json=payload
                ) as r:
                    if r.status_code == 400 and "think" in payload:
                        r.close()
                        fallback = {k: v for k, v in payload.items() if k != "think"}
                        with client.stream(
                            "POST", f"{self.base_url}/api/chat", json=fallback
                        ) as r2:
                            r2.raise_for_status()
                            for line in r2.iter_lines():
                                chunk = _parse_stream_line(line)
                                if chunk:
                                    yield chunk
                        return
                    r.raise_for_status()
                    for line in r.iter_lines():
                        chunk = _parse_stream_line(line)
                        if chunk:
                            yield chunk
        except (httpx.ConnectError, httpx.TimeoutException, httpx.HTTPStatusError) as exc:
            _raise_friendly_http_error(exc, self.base_url, self.model)


def _parse_stream_line(line: str) -> str:
    if not line:
        return ""
    try:
        obj = json.loads(line)
    except json.JSONDecodeError:
        return ""
    return obj.get("message", {}).get("content", "")


def get_provider(
    name: str | None = None, model: str | None = None
) -> Stage2Provider:
    chosen = (name or os.environ.get("JARVIS_PROVIDER", "ollama")).lower()
    if chosen in ("ollama", "local", ""):
        return OllamaProvider(model=model)
    raise ValueError(
        f"Unknown provider: {chosen}. JARVIS Stage 2 is local-only — use ollama."
    )
