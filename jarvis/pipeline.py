"""End-to-end compile: route → Stage 1 → Stage 2 → guardrails → format."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path

from jarvis.config_loader import JarvisConfig, load_config
from jarvis.formatter import format_ir, format_stage1
from jarvis.guardrails import GuardrailResult, check_guardrails
from jarvis.ir import CompiledIR
from jarvis.router import RouteDecision, should_run_stage2
from jarvis.stage1 import Stage1Result, run_stage1
from jarvis.stage1.masking import MaskResult
from jarvis.stage2 import Stage2Result, run_stage2
from jarvis.store import MetricsStore
from jarvis.tokens import count_tokens


@dataclass
class CompileResult:
    raw: str
    final: str
    stage1: Stage1Result
    route: RouteDecision
    stage2: Stage2Result | None = None
    ir: CompiledIR | None = None
    guardrails: GuardrailResult | None = None
    tokens_in: int = 0
    tokens_out: int = 0
    latency_ms: float = 0.0
    profile: str = "cli-agent"
    provider: str | None = None
    log_id: int | None = None
    errors: list[str] = field(default_factory=list)


def _restore_ir(ir: CompiledIR, masked: MaskResult) -> CompiledIR:
    if not masked.spans:
        return ir
    return CompiledIR(
        goal=masked.restore(ir.goal),
        scope=[masked.restore(s) for s in ir.scope],
        constraints=[masked.restore(c) for c in ir.constraints],
        verification=[masked.restore(v) for v in ir.verification],
        context=[masked.restore(c) for c in ir.context],
        inferred=[masked.restore(i) for i in ir.inferred],
    )


def compile_prompt(
    raw: str,
    *,
    profile: str = "cli-agent",
    provider_name: str | None = None,
    model: str | None = None,
    force_ai: bool = False,
    no_ai: bool = False,
    raw_mode: bool = False,
    cfg: JarvisConfig | None = None,
    cwd: Path | None = None,
    log: bool = True,
    store: MetricsStore | None = None,
) -> CompileResult:
    t0 = time.perf_counter()
    config = cfg or load_config()
    profile = config.validate_profile(profile)
    if store is None:
        store = MetricsStore()
    text = raw.strip()

    if raw_mode:
        route = should_run_stage2(text, raw=True)
        s1 = Stage1Result(
            text=text,
            masked=MaskResult(text=text, spans={}),
            applied_glossary=[],
            applied_snippets=[],
        )
        result = CompileResult(
            raw=text,
            final=text,
            stage1=s1,
            route=route,
            tokens_in=count_tokens(text),
            tokens_out=count_tokens(text),
            latency_ms=(time.perf_counter() - t0) * 1000,
            profile=profile,
        )
        if log:
            result.log_id = _persist(result, store)
        return result

    s1 = run_stage1(text, cfg=config, cwd=cwd)
    route = should_run_stage2(
        s1.text, force_ai=force_ai, no_ai=no_ai, raw=False
    )

    ir: CompiledIR | None = None
    s2: Stage2Result | None = None
    errors: list[str] = []
    provider_used: str | None = None

    if route.run_stage2:
        try:
            # Pass masked text (with ⟦P*⟧ placeholders) so Stage 2 cannot corrupt spans
            s2 = run_stage2(
                s1.masked.text,
                profile=profile,
                provider_name=provider_name,
                model=model,
                store=store,
            )
            provider_used = s2.provider
            formatted_masked = format_ir(s2.ir, profile)
            gr = check_guardrails(
                raw_input=text,
                stage1_text=s1.text,
                stage1_masked=s1.masked,
                ir=s2.ir,
                formatted=formatted_masked,
            )
            ir = _restore_ir(s2.ir, s1.masked)
            if gr.used_stage1_fallback:
                final = format_stage1(s1.text, profile)
            else:
                final = gr.output_text
        except Exception as exc:  # fail open
            errors.append(str(exc))
            gr = GuardrailResult(
                ok=False,
                reasons=[f"stage2 error: {exc}"],
                output_text=s1.text,
                used_stage1_fallback=True,
            )
            final = format_stage1(s1.text, profile)
    else:
        gr = None
        final = format_stage1(s1.text, profile)

    result = CompileResult(
        raw=text,
        final=final,
        stage1=s1,
        route=route,
        stage2=s2,
        ir=ir,
        guardrails=gr,
        tokens_in=count_tokens(text),
        tokens_out=count_tokens(final),
        latency_ms=(time.perf_counter() - t0) * 1000,
        profile=profile,
        provider=provider_used,
        errors=errors,
    )
    if log:
        result.log_id = _persist(result, store)
    return result


def _persist(result: CompileResult, store: MetricsStore | None) -> int:
    db = store or MetricsStore()
    return db.log_compile(
        {
            "raw": result.raw,
            "stage1": result.stage1.text,
            "stage2": result.ir.model_dump_json() if result.ir else None,
            "final": result.final,
            "profile": result.profile,
            "provider": result.provider,
            "mode": result.route.mode.value,
            "tokens_in": result.tokens_in,
            "tokens_out": result.tokens_out,
            "latency_ms": result.latency_ms,
            "stage2_ran": result.stage2 is not None,
            "cache_hit": bool(result.stage2 and result.stage2.cache_hit),
            "guardrail_ok": None
            if result.guardrails is None
            else result.guardrails.ok,
            "guardrail_reasons": (
                json.dumps(result.guardrails.reasons)
                if result.guardrails
                else None
            ),
        }
    )
