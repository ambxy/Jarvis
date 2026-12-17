"""Tests for compile diff preview and one-key bypass helpers."""

import io
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch

from jarvis.cli import build_parser, main
from jarvis.diff_preview import apply_preview_choice, format_compile_diff


def test_format_compile_diff_shows_raw_and_final():
    out = format_compile_diff(
        raw="hey fix auth please",
        final="Fix auth flow.\nScope: src/auth",
    )
    assert "hey fix auth please" in out
    assert "Fix auth flow." in out
    assert "--- raw ---" in out
    assert "--- compiled ---" in out


def test_format_compile_diff_identical_marks_unchanged():
    text = "same prompt"
    out = format_compile_diff(raw=text, final=text)
    assert "unchanged" in out.lower()


def test_apply_preview_choice_accept_keeps_final():
    assert apply_preview_choice("a", raw="raw", final="final", stage1="s1") == "final"
    assert apply_preview_choice("", raw="raw", final="final", stage1="s1") == "final"


def test_apply_preview_choice_raw_bypass():
    assert apply_preview_choice("r", raw="raw text", final="final", stage1="s1") == "raw text"


def test_apply_preview_choice_stage1_fallback():
    assert apply_preview_choice("s", raw="raw", final="final", stage1="stage1 text") == "stage1 text"


def test_cli_parser_has_diff_and_preview_flags():
    parser = build_parser()
    args = parser.parse_args(["--diff", "--preview", "hello"])
    assert args.diff is True
    assert args.preview is True


def test_cli_diff_prints_preview_on_stderr():
    err = io.StringIO()
    out = io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        main(["--no-ai", "--no-log", "--diff", "fix the auth client please"])
    assert "--- raw ---" in err.getvalue()
    assert "--- compiled ---" in err.getvalue()
    assert out.getvalue().strip()  # still emits compiled prompt on stdout


def test_cli_preview_raw_bypass_when_choice_is_r():
    err = io.StringIO()
    out = io.StringIO()
    with (
        redirect_stdout(out),
        redirect_stderr(err),
        patch("sys.stdin.isatty", return_value=True),
        patch("builtins.input", return_value="r"),
    ):
        main(["--no-ai", "--no-log", "--preview", "keep this exact phrasing please"])
    assert out.getvalue().strip() == "keep this exact phrasing please"
    assert "--- raw ---" in err.getvalue()
