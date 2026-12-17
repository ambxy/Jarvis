# Phase 3: Adaptive Dictionary Miner Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans or implement task-by-task with TDD.

**Goal:** Mine SQLite compile logs for glossary/snippet suggestions and expose `jv dict review` for human approval before anything is written to config.

**Architecture:** Offline analysis of the local `compiles` table. Suggestions are ranked, never auto-applied. Keep Stage 1 deterministic; the miner only proposes TOML edits.

**Tech Stack:** Python 3.11+, SQLite (existing MetricsStore), pytest

**Spec:** JARVIS_ARCHITECTURE_UPDATED.md §6 Phase 3

## Scope for this slice

1. Fetch recent compiles from MetricsStore
2. Mine frequent n-grams (2–4 words) from `raw` that expand differently in `stage1`/`final`
3. Rank suggestions and print a review list
4. CLI: `jv dict review` (read-only first; apply later)

## Non-goals (later Phase 3)

- Auto-writing glossary.toml without approval
- Replay-set A/B harness
- Embedding snippet retrieval
- Few-shot Stage 2 selection

---

### Task 1: Store helpers to read compile history ✅

**Files:**
- Modified: `jarvis/store.py`
- Test: `tests/test_miner.py`

- [x] **Step 1:** Write failing test `test_fetch_compiles_returns_recent_rows`
- [x] **Step 2:** Add `fetch_compiles(limit=100)` returning list[dict]
- [x] **Step 3:** Add `set_user_action(id, action)` for accept/edit/reject signals
- [x] **Step 4:** Commit

### Task 2: N-gram miner core ✅

**Files:**
- Created: `jarvis/miner.py`
- Test: `tests/test_miner.py`

- [x] **Step 1:** Failing test: given raw→stage1 pairs, miner finds repeated shorthand expansions
- [x] **Step 2:** Implement `mine_glossary_suggestions(rows) -> list[Suggestion]`
- [x] **Step 3:** Rank by frequency; skip already-known glossary keys
- [x] **Step 4:** Commit

### Task 3: CLI `jv dict review` ✅

**Files:**
- Modified: `jarvis/cli.py`
- Test: `tests/test_miner.py`

- [x] **Step 1:** Failing test for parser `--dict-review` / `dict review`
- [x] **Step 2:** Wire CLI to print ranked suggestions
- [ ] **Step 3:** Update USAGE.md
- [ ] **Step 4:** Commit + push

## Success criteria

- All existing tests still pass
- New miner tests cover empty DB, known glossary skip, ranked output
- No automatic writes to `config/glossary.toml`
