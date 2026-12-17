"""OpenAI markdown formatter for compiled IR."""
from jarvis.ir import CompiledIR


def openai_md(ir: CompiledIR) -> str:
    """Format IR as OpenAI markdown with table-style structure."""
    parts = []

    # Goal section
    parts.append(f"| Goal: {ir.goal}")

    # Scope section
    if ir.scope:
        parts.append(f"| Scope: {' | '.join(f'`{s}`' for s in ir.scope)}")
    else:
        parts.append("| Scope: -")

    # Constraints section
    if ir.constraints:
        parts.append(f"| Constraints: {' | '.join(ir.constraints)}")
    else:
        parts.append("| Constraints: -")

    # Verification section
    if ir.verification:
        parts.append(f"| Verify: {' | '.join(ir.verification)}")
    else:
        parts.append("| Verify: -")

    # Add divider and goal as paragraph
    parts.append("|")
    parts.append(f"{ir.goal}")

    return "\n".join(parts)