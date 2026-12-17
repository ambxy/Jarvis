"""Stage 1 pipeline: mask → fluff → glossary → snippets → restore."""

from __future__ import annotations

import fnmatch
import re
from dataclasses import dataclass
from pathlib import Path

from jarvis.config_loader import JarvisConfig, Snippet, load_config
from jarvis.stage1.masking import MaskResult, mask_protected


@dataclass
class Stage1Result:
    text: str
    masked: MaskResult
    applied_glossary: list[tuple[str, str]]
    applied_snippets: list[str]


def _strip_fluff(text: str, cfg: JarvisConfig) -> str:
    out = text
    for rule in cfg.fluff_rules:
        out = re.sub(rule.pattern, rule.replacement, out, flags=re.IGNORECASE)
    return out.strip()


def _expand_glossary(
    text: str, cfg: JarvisConfig
) -> tuple[str, list[tuple[str, str]]]:
    if not cfg.glossary:
        return text, []
    applied: list[tuple[str, str]] = []
    keys = sorted(cfg.glossary.keys(), key=len, reverse=True)
    lookup = {k.lower(): (k, cfg.glossary[k]) for k in keys}
    pattern = re.compile(
        r"\b(" + "|".join(re.escape(k) for k in keys) + r")\b",
        re.IGNORECASE,
    )

    def repl(m: re.Match[str]) -> str:
        orig_key, exp = lookup[m.group(1).lower()]
        applied.append((orig_key, exp))
        return exp

    return pattern.sub(repl, text), applied


def _matches_project(snippet: Snippet, cwd: Path) -> bool:
    if not snippet.project_globs:
        return True
    cwd_str = cwd.resolve().as_posix()
    # Ensure trailing slash for patterns like **/my-project/** to match the
    # directory when cwd is the project root (e.g. /home/user/my-project)
    cwd_for_fnmatch = cwd_str if cwd_str.endswith("/") else cwd_str + "/"
    for pat in snippet.project_globs:
        # fnmatch '**/my-project/**' needs trailing slash to match dir at root
        if fnmatch.fnmatch(cwd_for_fnmatch, pat):
            return True
        # Also try the cwd without trailing slash (for patterns without **)
        if fnmatch.fnmatch(cwd_str, pat):
            return True
        # Check if cwd itself matches the glob pattern (e.g. literal dir name)
        if (cwd / pat).exists():
            return True
    return False


_AUTO_MARKERS: dict[str, tuple[str, ...]] = {
    "style_ts": ("tsconfig.json",),
    "test_pnpm": ("pnpm-lock.yaml", "package.json"),
}


def _allow_auto_snippet(name: str, snippet: Snippet, cwd: Path) -> bool:
    if snippet.project_globs:
        return _matches_project(snippet, cwd)
    markers = _AUTO_MARKERS.get(name)
    if markers:
        return any((cwd / m).exists() for m in markers)
    return True


def _expand_snippets(
    text: str,
    cfg: JarvisConfig,
    cwd: Path | None = None,
) -> tuple[str, list[str]]:
    applied: list[str] = []
    out = text
    work_dir = cwd or Path.cwd()
    appended: list[str] = []

    def at_repl(m: re.Match[str]) -> str:
        name = m.group(1)
        snip = cfg.snippets.get(name)
        if not snip or not _matches_project(snip, work_dir):
            return m.group(0)
        applied.append(name)
        return snip.body.strip()

    out = re.sub(r"@([A-Za-z0-9_-]+)", at_repl, out)

    auto_map = [
        (re.compile(r"\busual style\b", re.I), "style_ts"),
        (re.compile(r"\bexisting tests\b", re.I), "test_pnpm"),
    ]
    for pat, name in auto_map:
        snip = cfg.snippets.get(name)
        if (
            snip
            and name not in applied
            and pat.search(out)
            and _allow_auto_snippet(name, snip, work_dir)
        ):
            appended.append(snip.body.strip())
            applied.append(name)

    if appended:
        out = out.rstrip() + "\n" + "\n".join(appended)

    out = re.sub(r"[ \t]{2,}", " ", out)
    out = re.sub(r"\n{3,}", "\n\n", out)
    return out.strip(), applied


def _normalize(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def run_stage1(
    raw: str,
    cfg: JarvisConfig | None = None,
    cwd: Path | None = None,
) -> Stage1Result:
    config = cfg or load_config()
    masked = mask_protected(raw)
    text = masked.text
    text = _strip_fluff(text, config)
    text, glossary_hits = _expand_glossary(text, config)
    text, snippet_hits = _expand_snippets(text, config, cwd=cwd)
    text = _normalize(text)
    text = masked.restore(text)
    remasked = mask_protected(text)
    return Stage1Result(
        text=text,
        masked=remasked,
        applied_glossary=glossary_hits,
        applied_snippets=snippet_hits,
    )
