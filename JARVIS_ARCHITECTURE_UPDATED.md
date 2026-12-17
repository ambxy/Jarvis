# JARVIS: Architecture Design

A personal, ultra-low-latency, local-first prompt compiler and optimizer middleware. JARVIS sits between you and AI interfaces such as CLI tools and coding agents. You type messy, natural-language thoughts; JARVIS compiles them into an unambiguous, token-efficient prompt that maximizes downstream output quality.

**Project direction:** JARVIS and FRIDAY are planned components; neither is implemented yet. JARVIS is the prompt compiler. FRIDAY will be a separate local agent/orchestrator that can consume JARVIS output, plan tasks, and operate approved local tools. They should share one Ollama service and one local model rather than maintaining separate model runtimes. The initial model available on the target machine is `gemma4:e4b`; treat it as the first benchmark candidate, not a permanently fixed choice.

**Claude/OpenRouter boundary:** FRIDAY should normally reason and operate locally. When explicitly instructed by the user to delegate a coding task, it may launch or interact with the user's already-configured Claude CLI/agent workflow in the VS Code terminal, which uses the existing OpenRouter setup. That delegated Claude work uses a cloud model; it is an opt-in execution path, not JARVIS's local inference backend or an automatic fallback. Do not replace, reconfigure, or expose the user's existing OpenRouter credentials.

## Contents

1. [High-Level Architecture](#1-high-level-architecture)
2. [Component Breakdown](#2-component-breakdown)
3. [Recommended Tech Stack](#3-recommended-tech-stack)
4. [Concrete Compilation Example](#4-concrete-compilation-example-cli-coding-task)
5. [Trade-offs and Edge Cases](#5-trade-offs-and-edge-cases)
6. [Phased MVP Roadmap](#6-phased-mvp-roadmap)
7. [Configuration Decisions and Remaining Questions](#7-configuration-decisions-and-remaining-questions)
8. [FRIDAY Integration (Planned)](#8-friday-integration-planned)

---

## 1. High-Level Architecture

```mermaid
flowchart TD
    subgraph IN["Input Layer (thin clients)"]
        A1["CLI: jv / stdin pipe"]
        A2["Hotkey + clipboard (Phase 2)"]
        A3["Local proxy, OpenAI/Anthropic-compatible (Phase 3)"]
    end

    A1 & A2 & A3 -->|"Unix socket / localhost"| D

    subgraph CORE["jarvisd (single local daemon, stays warm)"]
        D["Request Router<br/>mode + target detection, bypass flags"]
        D -->|"--raw / creative / code-heavy"| BYP["Bypass path"]
        D --> S1

        S1["STAGE 1: Deterministic Engine<br/>1. mask protected spans (code, paths, numbers, quotes)<br/>2. fluff stripping rules<br/>3. glossary + snippet expansion<br/>4. normalization"]

        S1 --> RT{"Needs semantic pass?<br/>length, ambiguity, complexity"}
        RT -->|"no (short or already tight)"| FMT
        RT -->|yes| CACHE{"Cache hit?"}
        CACHE -->|hit| FMT
        CACHE -->|miss| S2["STAGE 2: AI Semantic Compiler<br/>shared local Ollama model (initial: gemma4:e4b)<br/>structured output, target-agnostic IR"]

        S2 --> GR["Guardrails<br/>entity check, negation check,<br/>ratio floor, constraint count"]
        GR -->|pass| FMT
        GR -->|fail| FB["Fail-open: use Stage 1 output"]
        FB --> FMT

        FMT["Target Formatter<br/>profile: claude-xml | openai-md | cli-agent | raw"]
    end

    BYP --> OUT
    FMT --> OUT["Delivery<br/>stdout / clipboard / paste / optional FRIDAY handoff"]

    FMT --> LOG["Metrics + Feedback Store (SQLite)<br/>raw, s1, s2, final, tokens, latency, user action"]

    subgraph FRIDAY["FRIDAY (planned; not implemented)"]
        FR["Local agent/orchestrator<br/>consumes compiled task and plans actions"]
        FR --> OLLAMA["Shared Ollama service<br/>same local model used by JARVIS"]
        FR --> TOOLS["Approved local tools<br/>PowerShell, files, VS Code, browser"]
        FR -->|"only on explicit user request"| CLAUDE["Existing Claude CLI/agent in VS Code terminal<br/>via existing OpenRouter setup<br/>cloud delegation"]
    end

    FMT -.->|"optional compiled task"| FR
    S2 -.->|"shared local inference"| OLLAMA
    OUT -.->|"accept / edit / reject"| LOG
    LOG --> ADAPT["Adaptive Dictionary Miner (offline job)<br/>n-gram mining, edit-diff learning"]
    ADAPT -->|"suggested entries, human approval"| DICT[("Dictionary Store<br/>YAML/TOML in git")]
    DICT --> S1
```

**Key design idea:** Stage 2 produces a target-agnostic intermediate representation (IR), a small structured object: goal, scope, constraints, verification, context. The Target Formatter renders it per destination. This lets you add a new target without touching the LLM prompt, and it makes guardrails testable because you can diff structured fields. FRIDAY may consume this IR as its task specification; JARVIS remains useful independently of FRIDAY.

---

## 2. Component Breakdown

### Input Layer
Thin and dumb. Captures text and an optional target (`jv -t claude`), sends it to the daemon, and prints or copies the result. The CLI must not import heavy libraries. Cold-start cost is the biggest latency threat, which is why the client and the daemon are separate processes.

### Router
Decides the path before any compute is spent. It detects the mode (coding, research, creative, chat) from cheap heuristics such as keywords, presence of code fences, and length, and honors explicit flags (`--raw`, `--force-ai`). It also decides whether Stage 2 is worth running. Input under about 15 words that is already imperative usually skips it.

### Stage 1: Dictionary / Preprocessor (zero tokens, under 5 ms)
- **Protected span masking:** code blocks, file paths, URLs, numbers, quoted strings, and identifiers are replaced with placeholders (`⟦P1⟧`) and restored at the end. This is the foundation of the anti-lossy design: Stage 2 never sees them, so it cannot corrupt them.
- **Fluff rules:** a regex/phrase list that removes "hey so", "can you please", "I was wondering if", "thanks", and similar filler. Rules are ordered, tested, and conservative.
- **Glossary:** maps shorthand to expansions (`auth` → `src/auth/`, `tsx` → "TypeScript strict").
- **Snippets:** reusable context blocks invoked with `@name` (style guide, repo layout, test commands), optionally scoped by project directory.
- **Matching:** Aho-Corasick for multi-pattern lookup, with word-boundary safety.

### Stage 2: AI Compiler
A small model with a rigid system prompt, constrained to JSON-schema output (the IR). It has no creativity budget: temperature 0, short max tokens, few-shot examples drawn from your own accepted compilations. Its instructions are to restructure, disambiguate only what the input already implies, and never add requirements. A cache keyed on the hash of the Stage 1 output plus the profile avoids repeat calls.

### Guardrails
Run after Stage 2 and before delivery.
- Every masked placeholder is present exactly once.
- Negations ("don't", "never", "without") are preserved. Compare counts and positions against the input.
- Numbers, identifiers, and proper nouns in the input appear in the output.
- Compression ratio floor (for example, refuse outputs under 40% of the input length unless the input was mostly fluff).
- Constraint count in the output is at least the count in the input.
- Optional: embedding similarity between input and output above a threshold.
- On any failure, fail open to the Stage 1 output and flag it.

### Target Formatter
Pure templates, with no LLM involved. Profiles are TOML/Jinja files. Claude gets XML tags (`<task>`, `<constraints>`, `<context>`), OpenAI gets Markdown sections or JSON where useful, and CLI agents get terse imperative lines plus explicit file paths and a verification command.

### Feedback / Metrics Loop
SQLite logs raw, Stage 1 output, Stage 2 output, final output, token counts (before and after), latency per stage, and what you did next (accepted, edited, or reverted to raw). That last signal is the cheapest quality proxy you will get. The dictionary miner reads these logs. Keep this store local.

### FRIDAY integration boundary (planned)
FRIDAY is a separate agent runtime, not another name for the JARVIS daemon. It will receive a compiled task/IR from JARVIS (or accept a direct instruction), plan the work, request local model assistance through the same Ollama service, and execute through permissioned tool adapters. The two projects share inference infrastructure, not necessarily process or code boundaries.

FRIDAY's local tool adapters may cover PowerShell, filesystem operations, VS Code, browser automation, and project/test commands. Start with read-only inspection and explicit approval for edits, command execution with side effects, deletion, external communication, and other high-impact actions. Verify tool results rather than assuming an action succeeded.

When the user explicitly asks FRIDAY to use Claude, FRIDAY may invoke the existing Claude CLI/agent workflow from the VS Code terminal, preserving the current OpenRouter configuration. FRIDAY should pass only the task context needed, monitor the process/output, inspect the resulting diff, and run the requested verification. It must not silently switch to Claude/OpenRouter, automatically fall back to a cloud provider, change API settings, or print/store credentials. Clearly indicate when task content is being sent to a cloud model.

---

## 3. Recommended Tech Stack

| Layer | Choice | Why |
|---|---|---|
| Core daemon | **Python 3.12** (asyncio, Pydantic) | Fastest path for a solo dev, strong LLM tooling. Latency is solved by keeping the process warm, not by language choice. |
| Client | **Tiny Go or Rust binary** (or a Python script with zero heavy imports) | Python startup plus imports can cost 100 to 300 ms. A static binary starts in a few ms. Start with the Python script and swap it later if you feel the lag. |
| IPC | **Unix domain socket** (named pipe on Windows) | Lower overhead than HTTP and nothing exposed on the network. Add a localhost HTTP endpoint later for the proxy. |
| Dictionary | **TOML/YAML files in a git repo**, loaded into memory, Aho-Corasick via `pyahocorasick` | Human-editable, versioned, diffable. Hot reload on file change. |
| Local LLM | **Ollama**, with `keep_alive` set long. Initial benchmark candidate: the already-installed `gemma4:e4b`; JARVIS and FRIDAY should call the same Ollama server/model. | Avoid running duplicate model instances. Benchmark JSON/tool-call reliability, latency, VRAM/RAM use, and context length on the target laptop before locking the model. |
| External agent delegation | The user's existing Claude CLI/agent workflow in the VS Code terminal, configured through OpenRouter | Optional and explicit only: FRIDAY may invoke it when the user asks. This is cloud inference, not a local model or automatic fallback. Preserve the existing configuration and credentials. |
| Constrained output | JSON schema via Ollama's `format` parameter | Makes the IR parseable and guardrails deterministic while keeping JARVIS's semantic pass local. |
| Token counting | A local tokenizer where available, otherwise a consistent approximation | Exact counts matter less than consistent before/after comparisons; no provider count endpoint is required. |
| Storage | **SQLite** | Zero maintenance, one file, enough for everything here. |
| Cache | In-memory LRU backed by the SQLite table | Avoids repeat Stage 2 calls. |
| OS hotkey (Phase 2) | macOS: Hammerspoon or Raycast. Linux: a `wl-clipboard`/`xclip` script bound in your DE. Windows: AutoHotkey. | Reuses existing tools instead of writing a native app. |
| Proxy (Phase 3) | `mitmproxy` addon or a small FastAPI OpenAI-compatible shim | Intercept only the API calls you control by pointing base URLs at localhost. Avoid TLS interception of third-party web apps. |

### Latency budget (target under 500 ms perceived on the AI path)

| Step | Budget |
|---|---|
| Client to daemon | under 5 ms |
| Stage 1 | under 5 ms |
| Stage 2 (warm local model on GPU, about 100 output tokens) | roughly 200 to 600 ms |
| Guardrails | under 20 ms |
| Formatter | under 1 ms |

Stage 1 only responds in about 10 ms total. Stage 2 is the entire latency question, which is why the router and cache exist. The sub-500 ms target is an optimization goal, not a guarantee: benchmark the installed `gemma4:e4b` on the target machine (ASUS TUF, RTX 4060 Laptop 8GB VRAM, 16GB system RAM), including memory use and context settings.

---

## 4. Concrete Compilation Example (CLI coding task)

### Raw input
```
hey so i think the auth thing is broken again, like when the token expires it
just 401s and doesn't refresh, can you look at it and fix it, probably in the
api client somewhere, make sure you don't break the existing tests, and also
use our usual style, thanks
```
About 55 words, roughly 68 tokens.

### After Stage 1 (fluff stripped, glossary and snippets applied)
```
auth broken again. expired token → 401, no refresh. fix. likely src/api/client.ts
(+ src/auth/). don't break existing tests [pnpm test]. style: TS strict, no `any`,
named exports, prettier defaults.
```
Changes: removed "hey so i think", "like", "can you look at it and", "also", "thanks"; `auth thing` → `src/auth/`; `api client` → `src/api/client.ts`; `existing tests` → test command; `usual style` → expanded from the `@style_ts` snippet. About 60 tokens, and it contains information the raw input only gestured at.

### Final compiled prompt (cli-agent profile)
```
Bug: expired access token → 401; no refresh attempted.
Expected: on 401, refresh token, retry original request.
Scope: src/api/client.ts, src/auth/*
Constraints: TS strict; no `any`; named exports; don't alter public signatures
  unless required (flag if so).
Verify: `pnpm test` passes.
```
About 70 tokens.

### Honest token accounting
- Raw: about 68 tokens.
- Final: about 70 tokens.
- What you would have typed to get the same specificity (paths, style rules, test command spelled out): about 110 to 130 tokens.

So the savings are about 40 to 45% against the equivalent fully specified prompt, and roughly zero against the raw one. The real win on short prompts is **clarity and reuse**, not raw compression. Large token savings appear on long, rambling inputs and repeated context. Set expectations accordingly, and have the metrics dashboard report both comparisons.

Note that "don't alter public signatures unless required (flag if so)" is the only line not directly stated in the input. That is borderline, and exactly the type of addition a guardrail should flag. The compiler should mark any inferred line (for example, `[inferred]`) and let you accept or strip it.

---

## 5. Trade-offs and Edge Cases

### Latency overhead
Every Stage 2 call adds a few hundred milliseconds. Mitigations: skip routing for short inputs, cache aggressively, keep the model resident, and offer an async mode where Stage 1 output is available instantly and the Stage 2 result replaces it if you wait. For the hotkey flow, a visible "compiling…" state matters more than shaving another 100 ms.

### When NOT to compress or restructure
- **Creative writing and tone-sensitive tasks.** Phrasing is the instruction, so telegraphic rewriting destroys the signal.
- **Exploratory or ambiguous conversations.** Compression resolves ambiguity, and it may resolve it wrongly. Sometimes the downstream model should ask you.
- **Pasted code, logs, stack traces, legal text, or data.** These are masked and passed through verbatim.
- **Very short prompts.** Overhead exceeds benefit.
- **Nuance-bearing requests** with hedging, priorities, or emotional context ("I'm worried this migration will…").

The router should default to bypass when uncertain. A false skip costs you nothing; a false compression can cost you a bad answer.

### Lossy over-compression risks
Dropped negations, merged constraints, lost conditionals, and a stripped "why" that downstream models use to make good judgment calls. Always show a diff, make `jv --raw` one keystroke away, and keep a one-key "undo to Stage 1" in the UI.

### Downstream model sensitivity
Telegraphic prompts work well on strong models and can degrade weaker ones. The target profile should carry a `verbosity` setting.

### Measuring whether compiled prompts actually perform better
1. **Build a replay set:** 50 to 100 of your real prompts across task types, plus a few synthetic hard cases.
2. **A/B at the downstream model:** run raw vs. compiled against the same target model.
3. **Score objectively where possible:** unit tests and lint for coding tasks, exact-match for extraction, and a pairwise LLM judge with position-swapping for open-ended tasks. Spot-check the judge yourself.
4. **Live proxy metrics:** accept rate, edit-after-accept rate, retry rate (same intent re-asked within N minutes), and bypass rate.
5. **Track tokens and cost per successful task**, not per prompt. A shorter prompt that needs two retries is a loss.

Expect the first evaluation to show some categories where compilation hurts. That is useful, because those categories become router bypass rules.

---

## 6. Phased MVP Roadmap

### Phase 1: usable CLI in a weekend
- Python daemon-less version first: `jv` reads stdin or args, runs Stage 1, optionally Stage 2, and prints.
- TOML glossary, snippets, and fluff rules. Protected-span masking.
- Stage 2 via the shared local Ollama service with JSON-schema output; no automatic cloud fallback.
- Two profiles: `claude-xml` and `cli-agent`.
- Token counts before and after, printed to stderr.
- Entity and negation guardrails with fail-open.
- SQLite logging, even if nothing reads it yet.
- Stretch: split into a persistent daemon plus thin client once the lag is annoying.

### Phase 2: OS-wide integration and target profiles
- Warm daemon on a Unix socket, with the thin client.
- Hotkey flow: copy selection → compile → replace clipboard (or paste).
- `openai-md` profile, per-project snippet scoping, and a router with mode detection.
- Diff preview and one-key bypass.
- Optional local OpenAI-compatible proxy for your own scripts and agents.

### Phase 3: adaptive dictionary and evaluation harness
- Miner: frequent n-grams in raw prompts, repeated expansions you type by hand, and edit-diffs where you corrected the compiler. Output ranked suggestions for `jv dict review`, with approval required before anything is added.
- Replay-set runner and A/B reports, with a regression gate before dictionary or prompt changes ship.
- Few-shot selection for Stage 2 from your accepted outputs.
- Optional embedding-based snippet retrieval ("this prompt looks like the auth work, attach `@auth_context`").

### Phase 4: FRIDAY local agent integration (planned)
- Build FRIDAY as a separate local agent/orchestrator that consumes JARVIS's task IR. Neither component is assumed to exist until implemented.
- Reuse the same Ollama service and selected local model; do not launch duplicate model servers or keep separate copies loaded for JARVIS and FRIDAY.
- Add permissioned adapters for PowerShell, filesystem, VS Code, browser automation, and test commands. Begin with read-only actions and explicit approval for consequential actions.
- Add an opt-in Claude delegation adapter that invokes the existing Claude CLI/agent workflow in the VS Code terminal through the user's existing OpenRouter configuration. Do not replace or manage that configuration.
- Monitor delegated process output, inspect diffs, run verification, and report only confirmed results. Make cloud delegation visible and never invoke it as an automatic fallback.

---

## 7. Configuration Decisions and Remaining Questions

The following are the current working assumptions for the first implementation. Revisit them only if testing shows a concrete reason to change them.

1. **OS and shell:** Windows 11 with PowerShell is the primary target. Keep the IPC design compatible with Windows named pipes; WSL/Linux support can be added later if needed.
2. **Hardware:** ASUS TUF laptop, Intel i7-13620H, RTX 4060 Laptop GPU with 8GB VRAM, and 16GB DDR5 RAM. Performance and model placement must be measured on this hardware.
3. **Privacy and inference:** JARVIS and FRIDAY use local inference by default through Ollama. Do not add automatic cloud fallback. The only planned cloud path is explicit user-requested delegation to the existing Claude/OpenRouter terminal workflow; tell the user when task context will leave the machine.
4. **Languages:** Python 3.12 remains the proposed core implementation. Keep the client lightweight; a Go/Rust client can be considered later if startup latency justifies it.
5. **Primary targets:** PowerShell/terminal, VS Code, local project files, browser automation, and the existing Claude CLI/agent workflow configured through OpenRouter. JARVIS should format prompts for these targets without managing their credentials.
6. **Invocation preference:** Start with the CLI (`jv` and FRIDAY commands). Add a global hotkey/clipboard flow in Phase 2 after the CLI is reliable.
7. **Local model:** `gemma4:e4b` is already installed in Ollama and is the initial shared-model candidate. Do not assume it is final: benchmark structured JSON, tool calls, instruction preservation, latency, and memory use before choosing whether to keep it or compare another local model.

The next step is the Phase 1 file layout plus the Stage 2 system prompt and IR schema.


---

## 8. FRIDAY Integration (Planned)

FRIDAY is the future local execution layer; it has not been built yet. JARVIS and FRIDAY should remain separate modules with a simple contract: JARVIS compiles a request into a validated, target-agnostic IR, and FRIDAY consumes that IR to plan and carry out approved actions. FRIDAY can also accept direct instructions when prompt compilation is unnecessary.

Both components use one shared Ollama server and one selected local model. The current installed `gemma4:e4b` is the first candidate to evaluate. Keep the model decision configurable so a later benchmark can select a better model without redesigning either component.

FRIDAY's default operation is local: local planning, local memory, and local tools. For coding tasks, it can work with the terminal, VS Code, project files, and test commands. When the user explicitly says to use Claude, FRIDAY may hand the task to the already-configured Claude CLI/agent running in the VS Code terminal through OpenRouter, then monitor the run and verify its output. This specific delegation sends task data to the cloud; it must never happen silently or as an automatic fallback. The existing OpenRouter setup and credentials remain user-managed and unchanged.

The first implementation should prioritize a reliable CLI, explicit permissions, transparent tool logs, and verification. Voice, global hotkeys, richer desktop control, and broader personal-task automation can be added after the core agent loop is dependable.
