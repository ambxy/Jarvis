"""Offline adaptive dictionary miner (Phase 3).

Reads compile logs and proposes glossary entries. Never writes config.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from typing import Any, Iterable

from jarvis.config_loader import JarvisConfig, load_config

_WORD = re.compile(r"[A-Za-z][A-Za-z0-9_/-]*")
_STOP = frozenset(
    {
        "a",
        "an",
        "the",
        "to",
        "of",
        "and",
        "or",
        "in",
        "on",
        "for",
        "is",
        "are",
        "be",
        "it",
        "this",
        "that",
        "with",
        "from",
        "as",
        "at",
        "by",
        "so",
        "hey",
        "please",
        "can",
        "you",
        "i",
        "me",
        "my",
        "we",
        "our",
        "just",
        "like",
        "again",
        "thing",
        "fix",
        "check",
        "broken",
    }
)


@dataclass(frozen=True)
class Suggestion:
    key: str
    value: str
    count: int
    kind: str = "glossary"


def _tokens(text: str) -> list[str]:
    return [t.lower() for t in _WORD.findall(text or "")]


def _candidate_pairs(raw: str, expanded: str) -> list[tuple[str, str]]:
    """Find single raw tokens that appear to expand into longer stage1 tokens."""
    raw_toks = _tokens(raw)
    exp_toks = _tokens(expanded)
    if not raw_toks or not exp_toks:
        return []

    pairs: list[tuple[str, str]] = []
    exp_set = set(exp_toks)
    for tok in raw_toks:
        if tok in _STOP or len(tok) < 3:
            continue
        if tok in exp_set:
            continue
        # Prefer expansions that contain the shorthand as a path segment / substring.
        for et in exp_toks:
            if et == tok or tok in _STOP:
                continue
            if tok in et and len(et) > len(tok):
                pairs.append((tok, et))
                break
    return pairs


def mine_glossary_suggestions(
    rows: Iterable[dict[str, Any]],
    *,
    cfg: JarvisConfig | None = None,
    min_count: int = 2,
) -> list[Suggestion]:
    """Rank glossary suggestions from raw→stage1/final expansions."""
    config = cfg or load_config()
    known = {k.lower() for k in config.glossary}

    # key -> Counter of proposed values
    proposals: dict[str, Counter[str]] = defaultdict(Counter)
    for row in rows:
        raw = str(row.get("raw") or "")
        expanded = str(row.get("stage1") or row.get("final") or "")
        for key, value in _candidate_pairs(raw, expanded):
            if key in known:
                continue
            proposals[key][value] += 1

    suggestions: list[Suggestion] = []
    for key, counter in proposals.items():
        value, count = counter.most_common(1)[0]
        if count < min_count:
            continue
        suggestions.append(Suggestion(key=key, value=value, count=count))

    suggestions.sort(key=lambda s: (-s.count, s.key))
    return suggestions


def format_suggestions(suggestions: list[Suggestion]) -> str:
    if not suggestions:
        return "No glossary suggestions yet (need repeated expansions in compile logs)."
    lines = ["Suggested glossary entries (review before adding to config/glossary.toml):", ""]
    for i, s in enumerate(suggestions, 1):
        lines.append(f"{i}. {s.key} → {s.value}  (seen {s.count}×)")
    return "\n".join(lines)
