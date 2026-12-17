# JARVIS Phase 1-2 — Usage

Daemon-less CLI prompt compiler. Stage 1 is deterministic and local. Stage 2 runs locally via **Ollama** (initial candidate: `gemma4:e4b`), with fail-open guardrails to Stage 1 and no automatic cloud fallback.

## Setup

```bash
cd /c/Users/Amber/Desktop/JARVIS
.venv/Scripts/activate          # Git Bash on Windows
# or in PowerShell:
# .\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
```

### Ollama (shared local model)

1. Ensure Ollama is running (`ollama list` should show `gemma4:e4b`, or pull another model to benchmark).
2. Default model is `gemma4:e4b`; override anytime via `JARVIS_OLLAMA_MODEL` or `-m / --model`.

## Commands

```bash
# Stage 1 only (deterministic, no LLM)
jv --no-ai "hey so the auth thing is broken, don't break tests"

# Full compile (Stage 2 runs via Ollama when router decides)
jv -t cli-agent "hey so the auth thing is broken again, when the token expires it 401s and doesn't refresh"

# Force Stage 2 with explicit model & Claude XML profile
jv -t claude-xml --force-ai -m gemma4:e4b -f prompt.txt

# Raw passthrough
jv --raw "keep this exact phrasing"

# Show raw vs compiled on stderr (stdout stays pipe-clean)
jv --diff --no-ai "fix the flaky test in auth"

# Interactive accept / raw bypass / stage1 fallback
jv --preview "hey so the auth thing is broken, don't break tests"

# Warm daemon (Windows named pipe \\.\pipe\jarvis by default)
jv --daemon
# In another terminal:
jv --use-daemon --no-ai "fix the flaky test in auth"
# Or: set JARVIS_USE_DAEMON=1

# Clipboard compile (hotkey building block)
jv --clipboard --no-ai
# Optional AutoHotkey helper: scripts/jarvis-hotkey.ahk (Ctrl+Alt+J)

# Pipe into Windows clipboard
jv --no-ai "fix the flaky test in auth" | clip

# Inspect Stage 1, IR JSON, and final output
jv --show-stages --no-ai "usual style for the api client please"

# OpenAI-compatible local proxy (compiles prompts, returns compiled result)
jv --proxy
# or: jv --proxy --proxy-port 8765 --no-ai
# Server listens on http://127.0.0.1:8765 by default
# POST /v1/chat/completions with {"messages": [...], "model": "jarvis"}
```

### OpenAI-Compatible Proxy

Start the proxy server:

```bash
jv --proxy
# equivalent: python -m jarvis.proxy
```

Then send requests:

```bash
curl -X POST http://127.0.0.1:8765/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{"model": "cli-agent", "messages": [{"role": "user", "content": "fix the auth bug"}]}'
```

The proxy compiles each user message through the Stage 1 pipeline and returns the compiled prompt in an OpenAI-compatible `chat.completion` response. The `model` field selects the JARVIS profile (cli-agent, claude-xml, openai-md, raw).

### Dictionary review (Phase 3)

Review glossary suggestions mined from compile logs:

```bash
jv --dict-review
```

This runs a full compile pass plus prints ranked glossary suggestions (shorthand → expansion pairs seen repeatedly in `raw → stage1` logs) on stderr. Nothing is written to `config/glossary.toml` — suggestions are read-only and require human approval before being added manually.

Token counts and latency print on **stderr**; compiled prompt prints on **stdout**.

## Layout

```
jarvis/           # Python package
config/           # fluff.toml, glossary.toml, snippets/
data/             # SQLite logs (created on first run)
tests/
```
