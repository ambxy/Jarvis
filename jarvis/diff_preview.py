"""Compile diff preview and one-key bypass helpers."""

from __future__ import annotations


def format_compile_diff(*, raw: str, final: str) -> str:
    """Render a terminal-friendly raw vs compiled preview."""
    if raw == final:
        return "--- raw ---\n" + raw + "\n--- compiled ---\n(unchanged)\n" + final
    return (
        "--- raw ---\n"
        + raw
        + "\n--- compiled ---\n"
        + final
    )


def apply_preview_choice(
    choice: str,
    *,
    raw: str,
    final: str,
    stage1: str,
) -> str:
    """Map a one-key preview choice to the text that should be emitted."""
    key = (choice or "").strip().lower()[:1]
    if key == "r":
        return raw
    if key == "s":
        return stage1
    # default / empty / 'a' → accept compiled output
    return final
