"""Cheap heuristics: mode detection and whether Stage 2 is worth running."""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum


class Mode(str, Enum):
    CODING = "coding"
    RESEARCH = "research"
    CREATIVE = "creative"
    CHAT = "chat"


@dataclass
class RouteDecision:
    mode: Mode
    run_stage2: bool
    reason: str


_CODING_HINTS = re.compile(
    r"\b(fix|bug|error|test|refactor|implement|function|class|api|"
    r"typescript|python|rust|go\b|src/|\.[a-z]{1,4}\b|pr\b|ci\b)",
    re.I,
)
_RESEARCH_HINTS = re.compile(
    r"\b(explain|research|compare|why|how does|summarize|what is)\b", re.I
)
_CREATIVE_HINTS = re.compile(
    r"\b(poem|story|write like|tone|voice|creative|lyrics|metaphor)\b", re.I
)
_CODE_FENCE = re.compile(r"```")


def detect_mode(text: str) -> Mode:
    if _CREATIVE_HINTS.search(text):
        return Mode.CREATIVE
    if _CODING_HINTS.search(text) or _CODE_FENCE.search(text):
        return Mode.CODING
    if _RESEARCH_HINTS.search(text):
        return Mode.RESEARCH
    return Mode.CHAT


def should_run_stage2(
    text: str,
    *,
    force_ai: bool = False,
    raw: bool = False,
    no_ai: bool = False,
) -> RouteDecision:
    mode = detect_mode(text)
    words = text.split()

    if raw:
        return RouteDecision(mode=mode, run_stage2=False, reason="--raw bypass")
    if no_ai:
        return RouteDecision(mode=mode, run_stage2=False, reason="--no-ai")
    if force_ai:
        return RouteDecision(mode=mode, run_stage2=True, reason="--force-ai")

    # Creative / tone-sensitive: default bypass
    if mode == Mode.CREATIVE:
        return RouteDecision(
            mode=mode, run_stage2=False, reason="creative mode bypass"
        )

    # Very short already-imperative prompts
    if len(words) <= 15:
        return RouteDecision(
            mode=mode, run_stage2=False, reason="short input skip"
        )

    # Mostly code / logs — Stage 1 masking is enough
    if _CODE_FENCE.search(text) and len(words) < 40:
        return RouteDecision(
            mode=mode, run_stage2=False, reason="code-heavy short skip"
        )

    return RouteDecision(mode=mode, run_stage2=True, reason="semantic pass")
