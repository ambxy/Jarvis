"""Interactive terminal session with local Ollama, streaming TTS, and mic STT."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys

from jarvis import __version__
from jarvis.pipeline import compile_prompt
from jarvis.stage2.providers import OllamaError, OllamaProvider
from jarvis.voice.stt import MicListener
from jarvis.voice.tts import SentenceBuffer, SpeechQueue

INTERACTIVE_SYSTEM_PROMPT = """You are JARVIS, an ultra-fast, local personal AI assistant and prompt compiler.
You run entirely locally on the user's hardware via Ollama.
Be concise, direct, helpful, and natural. Do not write filler apologies or fluff.
If the user asks you to compile or improve a prompt, output a clean, structured prompt.
If the user asks a question or gives an instruction, respond clearly."""


def _print_banner(model: str, tts_on: bool, mic_ok: bool) -> None:
    width = min(72, shutil.get_terminal_size((72, 20)).columns)
    border = "═" * (width - 2)
    print(f"\n╔{border}╗")
    title = f"JARVIS v{__version__} — Local Terminal Assistant"
    print(f"║ {title.center(width - 4)} ║")
    status = f"Ollama: {model} | Voice/TTS: {'ON' if tts_on else 'OFF'} | Mic: {'READY' if mic_ok else 'UNAVAILABLE'}"
    print(f"║ {status.center(width - 4)} ║")
    print(f"╚{border}╝")
    print("Commands: /voice (speak via mic) | /listen (voice loop) | /mute | /compile <text> | /help | /exit\n")


def run_interactive(
    *,
    model: str | None = None,
    tts_enabled: bool = True,
    voice_loop: bool = False,
) -> None:
    # Ensure stdout/stderr are UTF-8 safe on Windows
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass

    chosen_model = model or os.environ.get("JARVIS_OLLAMA_MODEL", "gemma4:e4b")
    provider = OllamaProvider(model=chosen_model)
    tts = SpeechQueue(enabled=tts_enabled)
    mic = MicListener(model_size="base.en")
    mic_ok = mic.is_available()

    _print_banner(chosen_model, tts.enabled, mic_ok)

    messages: list[dict[str, str]] = [
        {"role": "system", "content": INTERACTIVE_SYSTEM_PROMPT}
    ]

    continuous_voice = voice_loop

    while True:
        try:
            user_text = ""
            if continuous_voice:
                if not mic_ok:
                    print("[jarvis] Mic unavailable, falling back to typed input.")
                    continuous_voice = False
                else:
                    tts.wait()
                    try:
                        user_text = mic.listen(prompt="Listening...")
                        if user_text:
                            print(f"jarvis (voice)> {user_text}")
                    except Exception as exc:
                        print(f"[jarvis] Mic error: {exc}", file=sys.stderr)
                        continuous_voice = False

            if not user_text:
                if continuous_voice:
                    continue
                try:
                    user_text = input("jarvis> ").strip()
                except EOFError:
                    print()
                    break

            if not user_text:
                continue

            # Command routing
            cmd = user_text.strip()
            normalized_cmd = cmd.rstrip(".!?").lower()
            if normalized_cmd in ("/exit", "/quit", "exit", "quit"):
                tts.speak("Goodbye.")
                tts.wait(timeout=2.0)
                break

            if cmd == "/help":
                print(
                    "\nJARVIS Interactive Commands:\n"
                    "  /voice           - Record a single instruction using your microphone\n"
                    "  /listen          - Toggle continuous hands-free voice loop\n"
                    "  /mute            - Toggle speech output on/off\n"
                    "  /compile <text>  - Compile <text> into an optimized prompt via Stage 1+2\n"
                    "  /model <name>    - Change active Ollama model (e.g. /model gemma4:e4b)\n"
                    "  /clear           - Clear conversation history\n"
                    "  !<cmd>           - Execute local shell command with safety confirmation\n"
                    "  /exit            - Quit\n"
                )
                continue

            if cmd == "/mute":
                tts.set_enabled(not tts.enabled)
                status = "unmuted (TTS active)" if tts.enabled else "muted (TTS disabled)"
                print(f"[jarvis] Voice output {status}.")
                continue

            if cmd == "/listen":
                if not mic_ok:
                    print("[jarvis] Cannot enable voice loop: no microphone detected.")
                else:
                    continuous_voice = not continuous_voice
                    state = "ACTIVE (speak to JARVIS)" if continuous_voice else "OFF"
                    print(f"[jarvis] Continuous voice loop is now {state}.")
                    if continuous_voice:
                        tts.speak("Voice loop active. I am listening.")
                continue

            if cmd == "/voice":
                if not mic_ok:
                    print("[jarvis] Microphone unavailable.")
                else:
                    tts.wait()
                    try:
                        heard = mic.listen(prompt="Listening...")
                        if heard:
                            print(f"jarvis (voice)> {heard}")
                            user_text = heard
                        else:
                            print("[jarvis] No speech detected.")
                            continue
                    except Exception as exc:
                        print(f"[jarvis] Mic error: {exc}", file=sys.stderr)
                        continue

            if cmd.startswith("/compile ") or cmd.startswith("/c "):
                raw_prompt = cmd.split(maxsplit=1)[1].strip()
                print("[jarvis] Compiling prompt with local pipeline...")
                res = compile_prompt(
                    raw_prompt,
                    model=chosen_model,
                    force_ai=True,
                )
                print("\n--- Compiled Prompt ---")
                print(res.final)
                print("-----------------------\n")
                tts.speak("Prompt compiled.")
                continue

            if cmd.startswith("/model "):
                parts = cmd.split(maxsplit=1)
                if len(parts) > 1 and parts[1].strip():
                    chosen_model = parts[1].strip()
                    provider = OllamaProvider(model=chosen_model)
                    print(f"[jarvis] Switched model to `{chosen_model}`.")
                    tts.speak(f"Model switched to {chosen_model}.")
                continue

            if cmd == "/clear":
                messages = [
                    {"role": "system", "content": INTERACTIVE_SYSTEM_PROMPT}
                ]
                tts.clear()
                print("[jarvis] Conversation history cleared.")
                continue

            # Safe shell command execution (! <cmd>)
            if user_text.startswith("!"):
                sh_cmd = user_text[1:].strip()
                if not sh_cmd:
                    continue
                try:
                    confirm = input(f"Run shell command `{sh_cmd}`? [y/N]: ").strip().lower()
                except EOFError:
                    confirm = "n"
                if confirm in ("y", "yes"):
                    print(f"[exec] Running: {sh_cmd}")
                    try:
                        subprocess.run(sh_cmd, shell=True, check=False)
                    except Exception as e:
                        print(f"[exec] Error: {e}", file=sys.stderr)
                else:
                    print("[exec] Skipped.")
                continue

            # Standard chat turn: stream reply & speech in real-time
            messages.append({"role": "user", "content": user_text})
            tts.clear()  # stop any previous pending speech on new turn

            sentence_buf = SentenceBuffer()
            assistant_chunks: list[str] = []

            print("\njarvis: ", end="", flush=True)

            try:
                for token in provider.chat_stream(messages):
                    sys.stdout.write(token)
                    sys.stdout.flush()
                    assistant_chunks.append(token)
                    for sent in sentence_buf.feed(token):
                        tts.speak(sent)

                rem = sentence_buf.flush()
                if rem:
                    tts.speak(rem)
                print("\n")

                full_reply = "".join(assistant_chunks).strip()
                if full_reply:
                    messages.append({"role": "assistant", "content": full_reply})
            except OllamaError as err:
                print(f"\n[jarvis error] {err}\n", file=sys.stderr)
                tts.speak(f"Error: {err}")
            except Exception as err:
                print(f"\n[jarvis error] Unexpected failure: {err}\n", file=sys.stderr)

        except KeyboardInterrupt:
            tts.clear()
            continuous_voice = False
            print("\n[jarvis] Interrupted. Type /exit to quit.")
            continue
        except Exception as exc:
            print(f"\n[jarvis] Error: {exc}", file=sys.stderr)

    tts.close()
