"""Post-Stage-2 safety checks; fail open to Stage 1 on any failure."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from jarvis.ir import CompiledIR
from jarvis.stage1.masking import MaskResult, missing_placeholders

_NEGATION = re.compile(
    r"\b(don't|dont|never|without|avoid|no|not|mustn't|must not|do not)\b",
    re.I,
)
_IDENT = re.compile(r"\b[a-zA-Z_][a-zA-Z0-9_/-]*\.[a-zA-Z0-9]+\b")


@dataclass
class GuardrailResult:
    ok: bool
    reasons: list[str] = field(default_factory=list)
    output_text: str = ""
    used_stage1_fallback: bool = False


def check_guardrails(
    *,
    raw_input: str,
    stage1_text: str,
    stage1_masked: MaskResult,
    ir: CompiledIR | None,
    formatted: str,
    ratio_floor: float = 0.4,
) -> GuardrailResult:
    reasons: list[str] = []

    if ir is None:
        return GuardrailResult(
            ok=False,
            reasons=["no IR"],
            output_text=stage1_text,
            used_stage1_fallback=True,
        )

    # 1. Every masked placeholder sent to Stage 2 must survive in output (if any existed)
    if stage1_masked.spans:
        missing = missing_placeholders(stage1_masked, formatted)
        if missing:
            reasons.append(f"placeholder missing: {missing}")

    # Restore protected spans before checking negations, length, and identifiers
    restored = stage1_masked.restore(formatted)

    # 2. Negation preservation: count in input vs restored output
    neg_in = len(_NEGATION.findall(raw_input))
    neg_out = len(_NEGATION.findall(restored))
    if neg_in > 0 and neg_out < neg_in:
        reasons.append(f"negation loss: input={neg_in} output={neg_out}")

    # 3. Constraint count floor
    if len(ir.constraints) == 0 and _NEGATION.search(raw_input):
        reasons.append("constraints empty despite negations in input")

    # 4. Compression ratio floor (vs Stage 1, which already stripped fluff)
    if stage1_text and len(restored) < ratio_floor * len(stage1_text):
        reasons.append(
            f"compression below floor: {len(restored)}/{len(stage1_text)}"
        )

    # 5. File-like identifiers from input should appear in restored output
    for ident in set(_IDENT.findall(raw_input)):
        if ident in stage1_text and ident not in restored:
            reasons.append(f"missing identifier: {ident}")

    if reasons:
        return GuardrailResult(
            ok=False,
            reasons=reasons,
            output_text=stage1_text,
            used_stage1_fallback=True,
        )

    return GuardrailResult(ok=True, reasons=[], output_text=restored)
