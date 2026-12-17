"""Target-agnostic intermediate representation for compiled prompts."""

from __future__ import annotations

from pydantic import BaseModel, Field


class CompiledIR(BaseModel):
    """Structured compile result produced by Stage 2."""

    goal: str = Field(description="Primary objective in one clear sentence")
    scope: list[str] = Field(
        default_factory=list,
        description="Files, modules, or areas in scope",
    )
    constraints: list[str] = Field(
        default_factory=list,
        description="Hard constraints and don'ts from the input",
    )
    verification: list[str] = Field(
        default_factory=list,
        description="How to verify success (commands, checks)",
    )
    context: list[str] = Field(
        default_factory=list,
        description="Relevant background already present in the input",
    )
    inferred: list[str] = Field(
        default_factory=list,
        description="Lines added by inference — mark for user review",
    )

    def as_plain(self) -> str:
        """Fallback plain-text rendering when no profile is applied."""
        lines: list[str] = []
        if self.goal:
            lines.append(self.goal)
        if self.scope:
            lines.append("Scope: " + ", ".join(self.scope))
        if self.constraints:
            lines.append("Constraints: " + "; ".join(self.constraints))
        if self.verification:
            lines.append("Verify: " + "; ".join(self.verification))
        if self.context:
            lines.append("Context: " + "; ".join(self.context))
        if self.inferred:
            for item in self.inferred:
                lines.append(f"[inferred] {item}")
        return "\n".join(lines)


IR_JSON_SCHEMA: dict = {
    "type": "object",
    "properties": {
        "goal": {"type": "string"},
        "scope": {"type": "array", "items": {"type": "string"}},
        "constraints": {"type": "array", "items": {"type": "string"}},
        "verification": {"type": "array", "items": {"type": "string"}},
        "context": {"type": "array", "items": {"type": "string"}},
        "inferred": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["goal", "scope", "constraints", "verification", "context", "inferred"],
    "additionalProperties": False,
}
