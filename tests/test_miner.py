"""Tests for Phase 3 adaptive dictionary miner."""

from pathlib import Path

from jarvis.config_loader import JarvisConfig
from jarvis.miner import Suggestion, mine_glossary_suggestions
from jarvis.store import MetricsStore


def test_fetch_compiles_returns_recent_rows(tmp_path: Path):
    store = MetricsStore(tmp_path / "m.db")
    store.log_compile({"raw": "fix auth", "stage1": "fix src/auth/", "final": "fix src/auth/"})
    store.log_compile({"raw": "fix api", "stage1": "fix src/api/", "final": "fix src/api/"})
    rows = store.fetch_compiles(limit=10)
    assert len(rows) == 2
    assert rows[0]["raw"] in {"fix auth", "fix api"}
    assert "id" in rows[0]


def test_set_user_action(tmp_path: Path):
    store = MetricsStore(tmp_path / "m.db")
    log_id = store.log_compile({"raw": "x", "stage1": "x", "final": "x"})
    store.set_user_action(log_id, "accepted")
    rows = store.fetch_compiles(limit=1)
    assert rows[0]["user_action"] == "accepted"


def test_mine_glossary_suggestions_finds_repeated_expansion():
    rows = [
        {"raw": "fix the auth thing", "stage1": "fix the src/auth/", "final": "fix the src/auth/"},
        {"raw": "auth is broken", "stage1": "src/auth/ is broken", "final": "src/auth/ is broken"},
        {"raw": "check auth again", "stage1": "check src/auth/ again", "final": "check src/auth/ again"},
    ]
    suggestions = mine_glossary_suggestions(rows, cfg=JarvisConfig(glossary={}))
    assert suggestions
    top = suggestions[0]
    assert isinstance(top, Suggestion)
    assert top.key == "auth"
    assert "src/auth" in top.value
    assert top.count >= 3


def test_mine_skips_existing_glossary_keys():
    rows = [
        {"raw": "fix auth", "stage1": "fix src/auth/", "final": "fix src/auth/"},
        {"raw": "auth broken", "stage1": "src/auth/ broken", "final": "src/auth/ broken"},
        {"raw": "auth again", "stage1": "src/auth/ again", "final": "src/auth/ again"},
    ]
    suggestions = mine_glossary_suggestions(
        rows, cfg=JarvisConfig(glossary={"auth": "src/auth/"})
    )
    assert all(s.key != "auth" for s in suggestions)


def test_cli_parser_has_dict_review_flag():
    from jarvis.cli import build_parser

    parser = build_parser()
    args = parser.parse_args(["--dict-review"])
    assert args.dict_review is True
