"""System prompt and few-shots for the AI semantic compiler."""

from __future__ import annotations

import json

SYSTEM_PROMPT = """You are JARVIS Stage 2: a prompt compiler, not a creative writer.

Your only job: restructure the user's already-cleaned input into a strict JSON IR.

Rules:
1. Restructure and disambiguate ONLY facts explicitly stated in the user input.
2. NEVER invent new requirements, file paths, errors, status codes, tools, or constraints.
3. NEVER copy words, filenames, or details from the example below into the output.
4. Preserve every negation (don't, never, without, avoid).
5. Preserve placeholders like ⟦P1⟧, ⟦P2⟧ verbatim in the relevant fields — never alter or drop them.
6. If something is implied but uncertain, put it in "inferred" — keep "inferred" empty when possible.
7. Prefer short imperative phrasing. No fluff, no apologies, no preamble.
8. Output ONLY valid JSON matching the schema. No markdown fences.

Schema fields:
- goal: one clear sentence for the primary objective
- scope: files/modules/areas mentioned in the input
- constraints: hard rules and don'ts from the input
- verification: how success is checked (only if stated in the input)
- context: background explicitly stated in the input
- inferred: anything inferred that was not explicit (usually [])
"""

# Neutral, placeholder-based example so small models don't leak domain specifics.
FEW_SHOTS: list[tuple[str, dict]] = [
    (
        "fix timeout in ⟦P1⟧, don't change public signatures, run ⟦P2⟧ after",
        {
            "goal": "Fix the timeout issue in ⟦P1⟧.",
            "scope": ["⟦P1⟧"],
            "constraints": ["don't change public signatures"],
            "verification": ["run ⟦P2⟧"],
            "context": [],
            "inferred": [],
        },
    ),
]


def build_messages(stage1_text: str) -> list[dict[str, str]]:
    messages: list[dict[str, str]] = [{"role": "system", "content": SYSTEM_PROMPT}]
    for user, ir in FEW_SHOTS:
        messages.append({"role": "user", "content": user})
        messages.append(
            {"role": "assistant", "content": json.dumps(ir, ensure_ascii=False)}
        )
    messages.append({"role": "user", "content": stage1_text})
    return messages
