"""Tests for SQLite-backed Stage 2 cache persistence."""

from jarvis.ir import CompiledIR
from jarvis.stage2.compiler import _CACHE, run_stage2
from jarvis.store import MetricsStore


def test_sqlite_cache_persistence(tmp_path):
    """Cache survives clearing the in-memory LRU (simulates process restart)."""
    store = MetricsStore(tmp_path / "cache.db")

    class CachedProvider:
        name = "cached-test"
        model = "test-model"
        call_count = 0

        def compile(self, text: str) -> CompiledIR:
            CachedProvider.call_count += 1
            return CompiledIR(
                goal=f"Goal for: {text}",
                scope=[text],
                constraints=[],
                verification=[],
                context=[],
                inferred=[],
            )

    CachedProvider.call_count = 0
    _CACHE._data.clear()

    result1 = run_stage2(
        "test input",
        provider=CachedProvider(),
        use_cache=True,
        store=store,
    )
    assert CachedProvider.call_count == 1
    assert result1.cache_hit is False
    assert result1.ir.goal == "Goal for: test input"

    # Simulate process restart: wipe in-memory LRU, keep SQLite
    _CACHE._data.clear()
    CachedProvider.call_count = 0

    result2 = run_stage2(
        "test input",
        provider=CachedProvider(),
        use_cache=True,
        store=store,
    )
    assert CachedProvider.call_count == 0
    assert result2.cache_hit is True
    assert result2.ir.goal == "Goal for: test input"
