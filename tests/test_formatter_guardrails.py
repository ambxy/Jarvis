from jarvis.formatter import format_ir
from jarvis.guardrails import check_guardrails
from jarvis.ir import CompiledIR
from jarvis.stage1.masking import mask_protected


def test_cli_agent_and_claude_xml():
    ir = CompiledIR(
        goal="Fix token refresh on 401",
        scope=["src/api/client.ts"],
        constraints=["don't break existing tests"],
        verification=["pnpm test"],
        context=["expired token returns 401"],
        inferred=[],
    )
    cli = format_ir(ir, "cli-agent")
    assert "Scope: src/api/client.ts" in cli
    assert "don't break" in cli

    xml = format_ir(ir, "claude-xml")
    assert "<task>" in xml
    assert "<constraints>" in xml
    assert "don't break existing tests" in xml


def test_guardrails_fail_open_on_negation_loss():
    raw = "fix auth but don't break tests"
    stage1 = "fix auth but don't break tests"
    masked = mask_protected(stage1)
    ir = CompiledIR(
        goal="Fix auth",
        scope=[],
        constraints=[],  # dropped don't
        verification=[],
        context=[],
        inferred=[],
    )
    formatted = "Fix auth"  # negation lost
    gr = check_guardrails(
        raw_input=raw,
        stage1_text=stage1,
        stage1_masked=masked,
        ir=ir,
        formatted=formatted,
    )
    assert not gr.ok
    assert gr.used_stage1_fallback
    assert gr.output_text == stage1
