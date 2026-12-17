"""Protect code, paths, URLs, numbers, and quotes from mutation."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

PLACEHOLDER_FMT = "⟦P{n}⟧"
PLACEHOLDER_RE = re.compile(r"⟦P(\d+)⟧")

# Order matters: more specific / longer spans first.
_PATTERNS: list[re.Pattern[str]] = [
    # Fenced code blocks
    re.compile(r"```[\s\S]*?```"),
    # Inline code
    re.compile(r"`[^`\n]+`"),
    # URLs
    re.compile(r"https?://[^\s<>\"'\]\)]+"),
    # Windows paths (C:\... or \\server\share)
    re.compile(r"(?:[A-Za-z]:\\(?:[^\\/:*?\"<>|\s]+\\)*[^\\/:*?\"<>|\s]*)"),
    re.compile(r"\\\\[^\\\s]+(?:\\[^\\\s]+)+"),
    # Unix / relative file paths with extension or nested dirs
    re.compile(
        r"(?:\.{0,2}/)?(?:[A-Za-z0-9_.-]+/)+[A-Za-z0-9_.-]+\.[A-Za-z0-9]+"
    ),
    re.compile(r"(?:src|lib|app|tests?|pkg|cmd)/[A-Za-z0-9_./-]+"),
    # Quoted strings (single-line; guard single quotes against English contractions like don't...won't)
    re.compile(r"\"(?:[^\"\\\n]|\\.)*\""),
    re.compile(r"(?<!\w)'(?:[^'\\\n]|\\.)*'(?!\w)"),
    # Numbers (incl. versions, decimals)
    re.compile(r"\b\d+(?:\.\d+)+\b"),
    re.compile(r"\b\d+\b"),
]


@dataclass
class MaskResult:
    text: str
    spans: dict[str, str] = field(default_factory=dict)

    def restore(self, text: str | None = None) -> str:
        out = self.text if text is None else text
        # Restore highest indices first so P10 isn't partially eaten by P1
        for key in sorted(self.spans.keys(), key=lambda k: -int(k[2:-1])):
            out = out.replace(key, self.spans[key])
        return out


def mask_protected(text: str) -> MaskResult:
    spans: dict[str, str] = {}
    counter = 0
    occupied: list[tuple[int, int]] = []

    def overlaps(start: int, end: int) -> bool:
        for a, b in occupied:
            if start < b and end > a:
                return True
        return False

    matches: list[tuple[int, int, str]] = []
    for pat in _PATTERNS:
        for m in pat.finditer(text):
            if overlaps(m.start(), m.end()):
                continue
            matches.append((m.start(), m.end(), m.group(0)))
            occupied.append((m.start(), m.end()))

    matches.sort(key=lambda t: t[0])

    parts: list[str] = []
    cursor = 0
    for start, end, value in matches:
        parts.append(text[cursor:start])
        counter += 1
        key = PLACEHOLDER_FMT.format(n=counter)
        spans[key] = value
        parts.append(key)
        cursor = end
    parts.append(text[cursor:])

    return MaskResult(text="".join(parts), spans=spans)


def missing_placeholders(original: MaskResult, output: str) -> list[str]:
    """Return placeholder keys from original that were dropped from output."""
    bad: list[str] = []
    for key in original.spans:
        if output.count(key) < 1:
            bad.append(key)
    return bad
