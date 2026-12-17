"""Load glossary, fluff rules, and snippets from TOML config."""

from __future__ import annotations

import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

if sys.version_info >= (3, 11):
    import tomllib
else:
    import tomli as tomllib  # type: ignore[no-redef]


def default_config_dir() -> Path:
    """Project config/ next to the package, or JARVIS_CONFIG override."""
    import os

    env = os.environ.get("JARVIS_CONFIG")
    if env:
        return Path(env)
    # jarvis/config_loader.py -> repo root / config
    return Path(__file__).resolve().parent.parent / "config"


@dataclass
class FluffRule:
    pattern: str
    replacement: str = ""


@dataclass
class Snippet:
    name: str
    body: str
    description: str = ""
    project_globs: list[str] = field(default_factory=list)


@dataclass
class JarvisConfig:
    fluff_rules: list[FluffRule] = field(default_factory=list)
    glossary: dict[str, str] = field(default_factory=dict)
    snippets: dict[str, Snippet] = field(default_factory=dict)
    config_dir: Path = field(default_factory=default_config_dir)

    def validate_profile(self, profile: str) -> str:
        from jarvis.formatter import PROFILES, normalize_profile

        normalized = normalize_profile(profile)
        if normalized not in PROFILES:
            raise ValueError(
                f"Unknown profile '{profile}'. Choose from: {', '.join(PROFILES)}"
            )
        return normalized


def _load_toml(path: Path) -> dict[str, Any]:
    with path.open("rb") as f:
        return tomllib.load(f)


def _coerce_globs(value: Any) -> list[str]:
    """Normalize project_globs from TOML: string -> [string], list -> list[str]."""
    if value is None:
        return []
    if isinstance(value, str):
        return [value] if value else []
    if isinstance(value, list):
        return [str(item) for item in value]
    return [str(value)]


def load_config(config_dir: Path | None = None) -> JarvisConfig:
    root = config_dir or default_config_dir()
    cfg = JarvisConfig(config_dir=root)

    fluff_path = root / "fluff.toml"
    if fluff_path.exists():
        data = _load_toml(fluff_path)
        for rule in data.get("rules", []):
            cfg.fluff_rules.append(
                FluffRule(
                    pattern=rule["pattern"],
                    replacement=rule.get("replacement", ""),
                )
            )

    glossary_path = root / "glossary.toml"
    if glossary_path.exists():
        data = _load_toml(glossary_path)
        entries = data.get("entries", {})
        if isinstance(entries, dict):
            cfg.glossary = {str(k): str(v) for k, v in entries.items()}

    snippets_dir = root / "snippets"
    if snippets_dir.is_dir():
        for path in sorted(snippets_dir.glob("*.toml")):
            data = _load_toml(path)
            name = str(data.get("name") or path.stem)
            body = str(data.get("body", "")).strip()
            cfg.snippets[name] = Snippet(
                name=name,
                body=body,
                description=str(data.get("description", "")),
                project_globs=_coerce_globs(data.get("project_globs")),
            )

    return cfg
