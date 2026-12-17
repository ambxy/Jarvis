"""Stage 2 orchestration: provider call + in-memory LRU cache."""

from __future__ import annotations

import hashlib
from collections import OrderedDict
from dataclasses import dataclass
from typing import TYPE_CHECKING

from jarvis.ir import CompiledIR
from jarvis.stage2.providers import Stage2Provider, get_provider

if TYPE_CHECKING:
    from jarvis.store import MetricsStore


class _LRU:
    def __init__(self, capacity: int = 256) -> None:
        self.capacity = capacity
        self._data: OrderedDict[str, CompiledIR] = OrderedDict()

    def get(self, key: str) -> CompiledIR | None:
        if key not in self._data:
            return None
        self._data.move_to_end(key)
        return self._data[key]

    def put(self, key: str, value: CompiledIR) -> None:
        if key in self._data:
            self._data.move_to_end(key)
        self._data[key] = value
        while len(self._data) > self.capacity:
            self._data.popitem(last=False)


_CACHE = _LRU()


@dataclass
class Stage2Result:
    ir: CompiledIR
    cache_hit: bool
    provider: str


def _cache_key(
    stage1_text: str, profile: str, provider: str, model: str = ""
) -> str:
    h = hashlib.sha256()
    h.update(provider.encode())
    h.update(b"\0")
    h.update(model.encode())
    h.update(b"\0")
    h.update(profile.encode())
    h.update(b"\0")
    h.update(stage1_text.encode())
    return h.hexdigest()


def run_stage2(
    stage1_text: str,
    *,
    profile: str = "cli-agent",
    provider: Stage2Provider | None = None,
    provider_name: str | None = None,
    model: str | None = None,
    use_cache: bool = True,
    store: MetricsStore | None = None,
) -> Stage2Result:
    backend = provider or get_provider(provider_name, model=model)
    backend_model = getattr(backend, "model", "") or ""
    key = _cache_key(stage1_text, profile, backend.name, backend_model)
    if use_cache:
        hit = _CACHE.get(key)
        if hit is not None:
            return Stage2Result(ir=hit, cache_hit=True, provider=backend.name)
        if store is not None:
            cached_json = store.get_stage2_cache(key)
            if cached_json is not None:
                try:
                    ir = CompiledIR.model_validate_json(cached_json)
                    _CACHE.put(key, ir)
                    return Stage2Result(ir=ir, cache_hit=True, provider=backend.name)
                except Exception:
                    pass  # Corrupt or invalid JSON - treat as miss

    ir = backend.compile(stage1_text)
    if use_cache:
        _CACHE.put(key, ir)
        if store is not None:
            store.set_stage2_cache(key, ir.model_dump_json())
    return Stage2Result(ir=ir, cache_hit=False, provider=backend.name)
