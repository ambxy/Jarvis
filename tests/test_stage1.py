from pathlib import Path

from jarvis.config_loader import Snippet, load_config
from jarvis.stage1 import run_stage1
from jarvis.stage1.masking import mask_protected

CONFIG = load_config(Path(__file__).resolve().parent.parent / "config")


def test_mask_code_and_path():
    raw = 'fix `src/api/client.ts` and keep "secret-token" intact'
    m = mask_protected(raw)
    assert "`src/api/client.ts`" not in m.text or "⟦P" in m.text
    assert "secret-token" not in m.text or '"secret-token"' not in m.text
    restored = m.restore()
    assert "`src/api/client.ts`" in restored
    assert '"secret-token"' in restored


def test_fluff_and_glossary_readme_example(tmp_path):
    (tmp_path / "package.json").write_text("{}", encoding="utf-8")
    (tmp_path / "tsconfig.json").write_text("{}", encoding="utf-8")
    raw = (
        "hey so i think the auth thing is broken again, like when the token expires it "
        "just 401s and doesn't refresh, can you look at it and fix it, probably in the "
        "api client somewhere, make sure you don't break the existing tests, and also "
        "use our usual style, thanks"
    )
    result = run_stage1(raw, cfg=CONFIG, cwd=tmp_path)
    text = result.text.lower()
    assert "hey so" not in text
    assert "thanks" not in text
    assert "src/auth/" in result.text
    assert "src/src/auth" not in result.text
    assert "src/api/client.ts" in result.text
    assert "don't" in result.text
    assert "doesn't" in result.text
    assert "pnpm test" in result.text
    assert "ts strict" in text


def test_auto_snippets_not_injected_in_non_ts_project(tmp_path):
    (tmp_path / "pyproject.toml").write_text("[project]\nname='demo'\n", encoding="utf-8")
    raw = "fix db pool, don't break existing tests, use usual style"
    result = run_stage1(raw, cfg=CONFIG, cwd=tmp_path)
    assert "pnpm test" not in result.text
    assert "TS strict" not in result.text

    explicit = run_stage1("fix db pool @test_pnpm", cfg=CONFIG, cwd=tmp_path)
    assert "pnpm test" in explicit.text


def test_contractions_not_masked_as_quotes():
    raw = "it doesn't refresh and don't break 'exact literal' paths"
    m = mask_protected(raw)
    assert list(m.spans.values()) == ["'exact literal'"]
    assert m.restore() == raw


def test_project_scoped_snippets(tmp_path):
    """Snippet only injects when cwd matches project_globs."""
    cfg = load_config(tmp_path / "config")
    cfg.snippets["project_only"] = Snippet(
        name="project_only",
        body="project style guide",
        project_globs=["**/my-project/**"],
    )

    # Test 1: outside any project directory
    outside = tmp_path / "other"
    outside.mkdir()
    result = run_stage1("@project_only test", cfg=cfg, cwd=outside)
    assert "project style guide" not in result.text

    # Test 2: cwd is a subdirectory of my-project (common case)
    my_project_src = tmp_path / "my-project" / "src"
    my_project_src.mkdir(parents=True)
    result = run_stage1("@project_only test", cfg=cfg, cwd=my_project_src)
    assert "project style guide" in result.text

    # Test 3: cwd is the my-project directory itself (root match)
    my_project_root = tmp_path / "my-project"
    result = run_stage1("@project_only test", cfg=cfg, cwd=my_project_root)
    assert "project style guide" in result.text


def test_project_globs_string_coercion(tmp_path):
    """project_globs string value in TOML is a single glob, not list of chars."""
    from jarvis.config_loader import _load_toml

    # Write a TOML with project_globs as string (user mistake)
    cfg_dir = tmp_path / "config"
    snip_dir = cfg_dir / "snippets"
    snip_dir.mkdir(parents=True)
    (snip_dir / "project_only.toml").write_text(
        'name = "project_only"\n'
        'body = "project style guide"\n'
        'project_globs = "**/my-project/**"\n',
        encoding="utf-8",
    )

    cfg = load_config(cfg_dir)
    snippet = cfg.snippets["project_only"]
    # String should be treated as single glob, not exploded to chars
    assert snippet.project_globs == ["**/my-project/**"], (
        f"String should become single-element list, got {snippet.project_globs}"
    )

    # And matching behaviour: outside shouldn't inject, inside should
    outside = tmp_path / "other"
    outside.mkdir()
    result = run_stage1("@project_only test", cfg=cfg, cwd=outside)
    assert "project style guide" not in result.text

    inside = tmp_path / "my-project"
    inside.mkdir()
    result = run_stage1("@project_only test", cfg=cfg, cwd=inside)
    assert "project style guide" in result.text
