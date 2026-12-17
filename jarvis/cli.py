"""jarvis / jv — prompt compiler and local voice assistant CLI."""

from __future__ import annotations

import argparse
import os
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
    p.add_argument(
        "--daemon",
        action="store_true",
        help="Run the warm local daemon (named pipe / socket) and block",
    )
    p.add_argument(
        "--use-daemon",
        action="store_true",
        help="Compile via the warm daemon when available",
    )
    p.add_argument(
        "--clipboard",
        action="store_true",
        help="Read prompt from clipboard and write compiled result back",
    )
    p.add_argument(
        "--proxy",
        action="store_true",
        help="Run the local OpenAI-compatible HTTP proxy (default :8765)",
    )
    p.add_argument(
        "--proxy-port",
        type=int,
        default=8765,
        help="Port for --proxy (default: 8765)",
    )
    p.add_argument(
        "--dict-review",
        action="store_true",
        help="Show glossary suggestions from compile logs after compiling",
    )
    p.add_argument("--no-log", action="store_true", help="Skip SQLite logging")
    p.add_argument("-v", "--version", action="version", version=f"jarvis {__version__}")
    return p


def main(argv: list[str] | None = None) -> None:
    _reconfigure_utf8()
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.daemon:
        from jarvis.daemon import run_daemon

        run_daemon()
        return

    if args.proxy:
        from jarvis.proxy import run_proxy

        run_proxy(port=args.proxy_port, no_ai=args.no_ai)
        return

    # Check if user explicitly asked for interactive, or gave no input on an interactive terminal
    has_prompt = bool(
        args.prompt or args.file or args.clipboard or (not sys.stdin.isatty())
    )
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
    if args.clipboard:
        from jarvis.clipboard import read_clipboard

        try:
            chunks.append(read_clipboard())
        except OSError as err:
            print(f"jarvis: clipboard read failed: {err}", file=sys.stderr)
            sys.exit(2)
    if args.prompt:
        chunks.append(" ".join(args.prompt))
    if args.file:
        chunks.append(Path(args.file).read_text(encoding="utf-8"))
    if not chunks and not sys.stdin.isatty():
        chunks.append(sys.stdin.read())
    raw = "\n".join(c for c in chunks if c).strip()
    if not raw:
        print("jarvis: no input (pass text, --file, --clipboard, pipe stdin, or run with no args for interactive mode)", file=sys.stderr)
        sys.exit(2)

    use_daemon = args.use_daemon or os.environ.get("JARVIS_USE_DAEMON", "").strip() in {
        "1",
        "true",
        "yes",
    }
    daemon_payload = None
    if use_daemon:
        from jarvis.daemon import DaemonClient

        try:
            daemon_payload = DaemonClient().compile(
                raw,
                profile=args.profile,
                provider_name=args.provider,
                model=args.model,
                force_ai=args.force_ai,
                no_ai=args.no_ai,
                raw_mode=args.raw,
                log=not args.no_log,
            )
        except OSError as err:
            print(f"jarvis: daemon unavailable ({err}); falling back to local compile", file=sys.stderr)
            daemon_payload = None

    if daemon_payload is not None:
        output = str(daemon_payload["final"])
        stage1_text = str(daemon_payload.get("stage1") or "")
        raw_text = str(daemon_payload.get("raw") or raw)
        print(
            f"jarvis: tokens {daemon_payload.get('tokens_in', 0)} → "
            f"{daemon_payload.get('tokens_out', 0)} | "
            f"{float(daemon_payload.get('latency_ms') or 0):.0f}ms | "
            f"mode={daemon_payload.get('mode', '?')} | "
            f"stage2={'yes' if daemon_payload.get('stage2') else 'no'} "
            f"({daemon_payload.get('reason', 'daemon')}) [daemon]",
            file=sys.stderr,
        )
        for err in daemon_payload.get("errors") or []:
            print(f"jarvis: warning: {err}", file=sys.stderr)
    else:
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
        output = result.final
        stage1_text = result.stage1.text
        raw_text = result.raw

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

    if args.diff or args.preview:
        print(format_compile_diff(raw=raw_text, final=output), file=sys.stderr)
    if args.preview and sys.stdin.isatty():
        try:
            choice = input("[a]ccept / [r]aw / [s]tage1 > ")
        except EOFError:
            choice = "a"
        output = apply_preview_choice(
            choice,
            raw=raw_text,
            final=output,
            stage1=stage1_text,
        )

    if args.clipboard:
        from jarvis.clipboard import write_clipboard

        try:
            write_clipboard(output)
        except (OSError, ValueError) as err:
            print(f"jarvis: clipboard write failed: {err}", file=sys.stderr)
            sys.exit(2)
        print("jarvis: compiled prompt written to clipboard", file=sys.stderr)
    else:
        sys.stdout.write(output)
        if not output.endswith("\n"):
            sys.stdout.write("\n")

    if args.dict_review:
        from jarvis.miner import mine_glossary_suggestions, format_suggestions

        store = MetricsStore()
        rows = store.fetch_compiles(limit=100)
        if rows:
            cfg = load_config()
            suggestions = mine_glossary_suggestions(rows, cfg=cfg)
            print(format_suggestions(suggestions), file=sys.stderr)
        else:
            print("No compile logs yet — run some compiles first.", file=sys.stderr)

    if args.speak:
        from jarvis.voice.tts import SpeechQueue

        tts = SpeechQueue(enabled=True)
        tts.speak(output)
        tts.wait(timeout=10.0)
        tts.close()


if __name__ == "__main__":
    main()
