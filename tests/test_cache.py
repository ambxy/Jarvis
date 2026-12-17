"""Tests for SQLite-backed Stage 2 cache persistence."""

import time

from jarvis.ir import CompiledIR
from jarvis.stage2.compiler import _CACHE, run_stage2
from jarvis.store import MetricsStore


def test_sqlite_cache_ignores_corrupt_row(tmp_path):
    """Corrupt JSON in SQLite cache row is treated as a miss, not raised."""
    store = MetricsStore(tmp_path / "corrupt.db")
    store.set_stage2_cache("badkey", "{not valid json")

    assert store.get_stage2_cache("badkey") == "{not valid json"

    class AlwaysProvider:
        name = "corrupt-provider"
        model = "m"
        call_count = 0

        def compile(self, text: str) -> CompiledIR:
            AlwaysProvider.call_count += 1
            return CompiledIR(
                goal="fresh",
                scope=[text],
                constraints=[],
                verification=[],
                context=[],
                inferred=[],
            )

    AlwaysProvider.call_count = 0
    _CACHE._data.clear()
    result = run_stage2(
        "test input",
        provider=AlwaysProvider(),
        use_cache=True,
        store=store,
    )
    # Corrupt row -> treated as miss, provider called fresh
    assert AlwaysProvider.call_count == 1
    assert result.cache_hit is False
    assert result.ir.goal == "fresh"


def test_sqlite_cache_empty_json_treated_as_miss(tmp_path):
    """Empty json string in SQLite cache row is treated as a miss, not raised."""
    store = MetricsStore(tmp_path / "empty.db")

    # Insert with empty string json — the code should handle this gracefully
    conn = store._connect()
    conn.execute(
        "INSERT INTO stage2_cache (key, json, ts) VALUES (?, '', ?)",
        ("emptykey", time.time()),
    )
    conn.commit()

    # get_stage2_cache returns None for empty json
    result = store.get_stage2_cache("emptykey")
    assert result is None, f"Expected None for empty json string, got {result!r}"

    _CACHE._data.clear()

    class FreshProvider:
        name = "empty-provider"
        model = "m"
        call_count = 0

        def compile(self, text: str) -> CompiledIR:
            FreshProvider.call_count += 1
            return CompiledIR(
                goal="fresh",
                scope=[text],
                constraints=[],
                verification=[],
                context=[],
                inferred=[],
            )

    FreshProvider.call_count = 0
    result = run_stage2(
        "test input",
        provider=FreshProvider(),
        use_cache=True,
        store=store,
    )
    assert FreshProvider.call_count == 1
    assert result.cache_hit is False
    assert result.ir.goal == "fresh"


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