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


def test_openai_md_includes_context_and_inferred():
    """OpenAI MD formatter must include context and inferred fields, not drop them."""
    ir = CompiledIR(
        goal="Fix auth flow",
        scope=[],
        constraints=[],
        verification=[],
        context=["user has OAuth token", "backend returns 401 for expired tokens"],
        inferred=["Add retry with exponential backoff"],
    )
    result = format_ir(ir, "openai-md")
    assert "| Context:" in result, "Context field missing from output"
    assert "OAuth token" in result, "Context content missing"
    assert "| Inferred:" in result, "Inferred field missing from output"
    assert "retry with exponential backoff" in result, "Inferred content missing"


def test_openai_md_no_goal_redundancy():
    """Goal should appear once in table, not twice. No standalone paragraph after divider."""
    ir = CompiledIR(
        goal="Fix token refresh",
        scope=[],
        constraints=[],
        verification=[],
        context=[],
        inferred=[],
    )
    result = format_ir(ir, "openai-md")
    # Goal appears as | Goal: Fix token refresh
    assert result.count("Fix token refresh") == 1, "Goal appears redundantly (expected once in table row)"


def test_openai_md_profile_normalized():
    """Profile string should be normalized before lookup (underscores -> hyphens, lowercase)."""
    ir = CompiledIR(
        goal="Test normalization",
        scope=[],
        constraints=[],
        verification=[],
        context=[],
        inferred=[],
    )
    # Both should produce the same output
    result1 = format_ir(ir, "openai_md")  # underscore
    result2 = format_ir(ir, "OPENAI-MD")  # uppercase
    assert result1 == result2, "Profile normalization inconsistent"
