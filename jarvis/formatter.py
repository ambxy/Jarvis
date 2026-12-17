"""Pure target formatters — no LLM."""

from __future__ import annotations

from jarvis.formatter_openai_md import openai_md
from jarvis.ir import CompiledIR

PROFILES = ("cli-agent", "claude-xml", "openai-md", "raw")


def normalize_profile(profile: str) -> str:
    """Canonical profile normalization — lowercase, underscores to hyphens."""
    return profile.lower().replace("_", "-")


def format_ir(ir: CompiledIR, profile: str = "cli-agent") -> str:
    profile = normalize_profile(profile)
    if profile == "raw":
        return ir.as_plain()
    if profile == "claude-xml":
        return _claude_xml(ir)
    if profile == "openai-md":
        return openai_md(ir)
    if profile == "cli-agent":
        return _cli_agent(ir)
    raise ValueError(f"Unknown profile '{profile}'. Choose from: {', '.join(PROFILES)}")


def format_stage1(text: str, profile: str = "cli-agent") -> str:
    """When Stage 2 is skipped, lightly wrap Stage 1 text for the target."""
    profile = normalize_profile(profile)
    if profile == "claude-xml":
        return f"<task>\n{text}\n</task>"
    return text


def _cli_agent(ir: CompiledIR) -> str:
    lines: list[str] = []
    if ir.goal:
        # Prefer "Bug:" / task-style if goal looks like a bug fix
        g = ir.goal
        if g.lower().startswith(("fix", "bug")):
            lines.append(g if ":" in g[:8] else f"Bug: {g}")
        else:
            lines.append(g)
    if ir.context:
        for c in ir.context:
            if not c.endswith("."):
                c = c + "."
            # Avoid duplicating goal
            if c.rstrip(".") != ir.goal.rstrip("."):
                lines.append(c)
    if ir.scope:
        lines.append("Scope: " + ", ".join(ir.scope))
    if ir.constraints:
        lines.append("Constraints: " + "; ".join(ir.constraints))
    if ir.verification:
        lines.append("Verify: " + "; ".join(ir.verification))
    for item in ir.inferred:
        lines.append(f"[inferred] {item}")
    return "\n".join(lines).strip()


def _claude_xml(ir: CompiledIR) -> str:
    parts: list[str] = ["<task>", ir.goal.strip(), "</task>"]
    if ir.scope:
        parts.append("<scope>")
        for s in ir.scope:
            parts.append(f"- {s}")
        parts.append("</scope>")
    if ir.constraints:
        parts.append("<constraints>")
        for c in ir.constraints:
            parts.append(f"- {c}")
        parts.append("</constraints>")
    if ir.context:
        parts.append("<context>")
        for c in ir.context:
            parts.append(f"- {c}")
        parts.append("</context>")
    if ir.verification:
        parts.append("<verification>")
        for v in ir.verification:
            parts.append(f"- {v}")
        parts.append("</verification>")
    if ir.inferred:
        parts.append("<inferred>")
        for i in ir.inferred:
            parts.append(f"- {i}")
        parts.append("</inferred>")
    return "\n".join(parts)
