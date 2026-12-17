"""Tests for the openai-md target profile formatter."""

from jarvis.formatter import format_ir, PROFILES
from jarvis.ir import CompiledIR


def test_openai_md_format():
    ir = CompiledIR(
        goal="Fix token refresh",
        scope=["src/api/client.ts"],
        constraints=["don't break tests"],
        verification=["pnpm test"],
        context=["expired token returns 401"],
        inferred=[],
    )
    result = format_ir(ir, "openai-md")
    assert "| Goal:" in result
    assert "src/api/client.ts" in result
    assert "don't break tests" in result
    assert "Verify: pnpm test" in result


def test_openai_md_in_profiles_tuple():
    assert "openai-md" in PROFILES
