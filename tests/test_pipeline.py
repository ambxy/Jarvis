from pathlib import Path

import pytest

from jarvis.config_loader import load_config
from jarvis.ir import CompiledIR
from jarvis.pipeline import compile_prompt
from jarvis.stage2.providers import OllamaProvider, get_provider
from jarvis.store import MetricsStore

CONFIG = load_config(Path(__file__).resolve().parent.parent / "config")


def test_compile_no_ai(tmp_path):
    raw = (
        "hey so i think the auth thing is broken again, like when the token expires it "
        "just 401s and doesn't refresh, can you look at it and fix it, probably in the "
        "api client somewhere, make sure you don't break the existing tests, and also "
        "use our usual style, thanks"
    )
    store = MetricsStore(tmp_path / "test.db")
    result = compile_prompt(
        raw,
        profile="cli-agent",
        no_ai=True,
        cfg=CONFIG,
        store=store,
        log=True,
    )
    assert result.stage2 is None
    assert "src/api/client.ts" in result.final
    assert result.tokens_out > 0
    assert result.log_id is not None


def test_raw_passthrough(tmp_path):
    store = MetricsStore(tmp_path / "test.db")
    result = compile_prompt(
        "leave me alone",
        raw_mode=True,
        cfg=CONFIG,
        store=store,
    )
    assert result.final.strip() == "leave me alone"


def test_invalid_profile_raises():
    with pytest.raises(ValueError):
        compile_prompt("test", profile="invalid-profile", cfg=CONFIG)


def test_cache_hit_when_store_auto_created(tmp_path):
    """compile_prompt auto-creates store; same prompt twice should hit SQLite cache on 2nd call."""
    import jarvis.store as store_mod
    from jarvis.stage2.compiler import _CACHE

    # Patch default db path for this test's isolation
    orig_default = store_mod.default_db_path

    def fake_default():
        return tmp_path / "jarvis.db"

    store_mod.default_db_path = fake_default  # type: ignore[method-assign]
    store_mod.MetricsStore.default_db_path = fake_default  # type: ignore[attr-defined]

    _CACHE._data.clear()
    try:
        result1 = compile_prompt(
            "fix auth token refresh in api client, don't break tests",
            profile="cli-agent",
            force_ai=True,
            cfg=CONFIG,
        )
        _CACHE._data.clear()
        result2 = compile_prompt(
            "fix auth token refresh in api client, don't break tests",
            profile="cli-agent",
            force_ai=True,
            cfg=CONFIG,
        )
        # On 2nd call, stage2 should have been a cache hit
        assert result2.stage2 is not None, "stage2 should be populated from cache"
        assert result2.stage2.cache_hit is True, "2nd call should hit SQLite cache"
    finally:
        store_mod.default_db_path = orig_default  # type: ignore[method-assign]


def test_local_only_provider_selection():
    p = get_provider()
    assert isinstance(p, OllamaProvider)
    assert p.model == "gemma4:e4b"

    custom = get_provider("ollama", model="llama3.2:3b")
    assert isinstance(custom, OllamaProvider)
    assert custom.model == "llama3.2:3b"

    with pytest.raises(ValueError, match="local-only"):
        get_provider("openrouter")


def test_stage2_mocked_and_fail_open(tmp_path, monkeypatch):
    class FakeOllama:
        name = "ollama"
        model = "gemma4:e4b"

        def compile(self, stage1_text: str) -> CompiledIR:
            assert "⟦P1⟧" in stage1_text
            assert "⟦P2⟧" in stage1_text
            return CompiledIR(
                goal="Fix token refresh in ⟦P2⟧",
                scope=["⟦P2⟧", "⟦P1⟧"],
                constraints=["don't break existing tests"],
                verification=["pnpm test"],
            )

    monkeypatch.setattr(
        "jarvis.stage2.compiler.get_provider",
        lambda name=None, model=None: FakeOllama(),
    )
    store = MetricsStore(tmp_path / "stage2.db")
    res = compile_prompt(
        "fix auth thing in api client, don't break existing tests",
        profile="cli-agent",
        force_ai=True,
        cfg=CONFIG,
        store=store,
    )
    assert res.stage2 is not None
    assert res.guardrails is not None and res.guardrails.ok
    assert "Fix token refresh in src/api/client.ts" in res.final
    assert "src/auth/" in res.final


def test_stage2_guardrail_fails_open_when_placeholder_dropped(tmp_path, monkeypatch):
    class BadFakeOllama:
        name = "ollama"
        model = "gemma4:e4b"

        def compile(self, stage1_text: str) -> CompiledIR:
            # Drops protected placeholders -> must fail guardrails and fall back to Stage 1
            return CompiledIR(
                goal="Fix 401 token refresh",
                scope=["src/unrelated.ts"],
                constraints=["don't break existing tests"],
                verification=[],
            )

    monkeypatch.setattr(
        "jarvis.stage2.compiler.get_provider",
        lambda name=None, model=None: BadFakeOllama(),
    )
    store = MetricsStore(tmp_path / "failopen.db")
    res = compile_prompt(
        "fix the auth refresh in the api client, don't break existing tests",
        profile="cli-agent",
        force_ai=True,
        cfg=CONFIG,
        store=store,
    )
    assert res.guardrails is not None
    assert not res.guardrails.ok
    assert res.guardrails.used_stage1_fallback
    assert "src/auth/" in res.final
    assert "src/api/client.ts" in res.final
    assert "src/unrelated.ts" not in res.final

    class BrokenOllama:
        name = "ollama"
        model = "gemma4:e4b"

        def compile(self, stage1_text: str) -> CompiledIR:
            raise ConnectionError("ollama down")

    monkeypatch.setattr(
        "jarvis.stage2.compiler.get_provider",
        lambda name=None, model=None: BrokenOllama(),
    )
    fail_res = compile_prompt(
        "another prompt that triggers stage2 fallback cleanly",
        profile="cli-agent",
        force_ai=True,
        cfg=CONFIG,
        store=store,
    )
    assert fail_res.guardrails is not None
    assert fail_res.guardrails.used_stage1_fallback
    assert fail_res.errors
    assert "another prompt" in fail_res.final
