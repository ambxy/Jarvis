"""OpenAI markdown formatter for compiled IR."""
from jarvis.ir import CompiledIR


def openai_md(ir: CompiledIR) -> str:
    """Format IR as OpenAI markdown with table-style structure."""
    parts = []

    parts.append(f"| Goal: {ir.goal}")

    if ir.scope:
        parts.append(f"| Scope: {' | '.join(f'`{s}`' for s in ir.scope)}")
    else:
        parts.append("| Scope: -")

    if ir.constraints:
        parts.append(f"| Constraints: {' | '.join(ir.constraints)}")
    else:
        parts.append("| Constraints: -")

    if ir.verification:
        parts.append(f"| Verify: {' | '.join(ir.verification)}")
    else:
        parts.append("| Verify: -")

    if ir.context:
        parts.append(f"| Context: {' | '.join(ir.context)}")
    else:
        parts.append("| Context: -")

    if ir.inferred:
        parts.append(f"| Inferred: {' | '.join(ir.inferred)}")
    else:
        parts.append("| Inferred: -")

    return "\n".join(parts)