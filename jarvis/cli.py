"""jarvis / jv — prompt compiler and local voice assistant CLI."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from jarvis import __version__
from jarvis.diff_preview import apply_preview_choice, format_compile_diff
from jarvis.formatter import PROFILES
from jarvis.pipeline import compile_prompt


def _reconfigure_utf8() -> None:
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, "reconfigure"):
            try:
                s.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="jarvis",
        description="JARVIS — prompt compiler and local voice assistant (Ollama)",
    )
    p.add_argument("prompt", nargs="*", help="Prompt text (omit on TTY for interactive mode)")
    p.add_argument("-f", "--file", help="Read prompt from file")
    p.add_argument(
        "-i",
        "--interactive",
        action="store_true",
        help="Launch interactive terminal assistant",
    )
    p.add_argument(
        "--voice",
        action="store_true",
        help="Launch interactive mode with continuous microphone listening",
    )
    p.add_argument(
        "--no-voice",
        "--mute",
        dest="no_voice",
        action="store_true",
        help="Disable text-to-speech voice output",
    )
    p.add_argument(
        "--speak",
        action="store_true",
        help="Speak the compiled prompt aloud using TTS (single-shot mode)",
    )
    p.add_argument(
        "-t",
        "--target",
        "--profile",
        dest="profile",
        default="cli-agent",
        choices=list(PROFILES),
        help="Target profile (default: cli-agent)",
    )
    p.add_argument(
        "--provider",
        choices=["ollama"],
        default=None,
        help="Stage 2 backend (default: ollama)",
    )
    p.add_argument(
        "-m",
        "--model",
        default=None,
        help="Ollama model name (default: JARVIS_OLLAMA_MODEL or gemma4:e4b)",
    )
    p.add_argument("--force-ai", action="store_true", help="Always run Stage 2")
    p.add_argument("--no-ai", action="store_true", help="Stage 1 only")
    p.add_argument("--raw", action="store_true", help="Passthrough, no compile")
    p.add_argument(
        "--show-stages",
        action="store_true",
        help="Print Stage 1 / IR / guardrail info to stderr",
    )
    p.add_argument(
        "--diff",
        action="store_true",
        help="Show raw vs compiled preview on stderr",
    )
    p.add_argument(
        "--preview",
        action="store_true",
        help="Interactive accept / raw / stage1 choice after compile",
    )
    p.add_argument("--no-log", action="store_true", help="Skip SQLite logging")
    p.add_argument("-v", "--version", action="version", version=f"jarvis {__version__}")
    return p


def main(argv: list[str] | None = None) -> None:
    _reconfigure_utf8()
    parser = build_parser()
    args = parser.parse_args(argv)

    # Check if user explicitly asked for interactive, or gave no input on an interactive terminal
    has_prompt = bool(args.prompt or args.file or (not sys.stdin.isatty()))
    if args.interactive or args.voice or not has_prompt:
        if sys.stdin.isatty() or args.interactive or args.voice:
            from jarvis.interactive import run_interactive

            run_interactive(
                model=args.model,
                tts_enabled=not args.no_voice,
                voice_loop=args.voice,
            )
            return

    # Single-shot compilation mode
    chunks: list[str] = []
    if args.prompt:
        chunks.append(" ".join(args.prompt))
    if args.file:
        chunks.append(Path(args.file).read_text(encoding="utf-8"))
    if not chunks and not sys.stdin.isatty():
        chunks.append(sys.stdin.read())
    raw = "\n".join(c for c in chunks if c).strip()
    if not raw:
        print("jarvis: no input (pass text, --file, pipe stdin, or run with no args for interactive mode)", file=sys.stderr)
        sys.exit(2)

    result = compile_prompt(
        raw,
        profile=args.profile,
        provider_name=args.provider,
        model=args.model,
        force_ai=args.force_ai,
        no_ai=args.no_ai,
        raw_mode=args.raw,
        log=not args.no_log,
    )

    # Metrics on stderr so stdout stays pipe-clean
    print(
        f"jarvis: tokens {result.tokens_in} → {result.tokens_out} | "
        f"{result.latency_ms:.0f}ms | mode={result.route.mode.value} | "
        f"stage2={'yes' if result.stage2 else 'no'} "
        f"({result.route.reason})",
        file=sys.stderr,
    )
    if result.errors:
        for err in result.errors:
            print(f"jarvis: warning: {err}", file=sys.stderr)
    if result.guardrails and not result.guardrails.ok:
        print(
            f"jarvis: guardrails failed → Stage 1 fallback: "
            f"{'; '.join(result.guardrails.reasons)}",
            file=sys.stderr,
        )
    if args.show_stages:
        print("--- stage1 ---", file=sys.stderr)
        print(result.stage1.text, file=sys.stderr)
        if result.ir:
            print("--- ir ---", file=sys.stderr)
            print(result.ir.model_dump_json(indent=2), file=sys.stderr)
        print("--- final ---", file=sys.stderr)

    output = result.final
    if args.diff or args.preview:
        print(format_compile_diff(raw=result.raw, final=result.final), file=sys.stderr)
    if args.preview and sys.stdin.isatty():
        try:
            choice = input("[a]ccept / [r]aw / [s]tage1 > ")
        except EOFError:
            choice = "a"
        output = apply_preview_choice(
            choice,
            raw=result.raw,
            final=result.final,
            stage1=result.stage1.text,
        )

    sys.stdout.write(output)
    if not output.endswith("\n"):
        sys.stdout.write("\n")

    if args.speak:
        from jarvis.voice.tts import SpeechQueue

        tts = SpeechQueue(enabled=True)
        tts.speak(result.final)
        tts.wait(timeout=10.0)
        tts.close()


if __name__ == "__main__":
    main()
