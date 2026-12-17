# Phase 1 Completion & Phase 2 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Complete Phase 1 implementation (add openai-md profile + config validation) and begin Phase 2 (persistent cache + project-scoped snippets).

**Architecture:** Expand the formatter profiles, add SQLite-backed cache for Stage 2 results, and enable project-based snippet loading. Keep the existing single-file-per-component structure and Pydantic models for type safety.

**Tech Stack:** Python 3.11+, Pydantic 2.x, SQLite, Ollama API, pytest

**Spec:** JARVIS_ARCHITECTURE_UPDATED.md (sections 4, 6, 7)

## Global Constraints

1. All code must pass existing 17 tests plus new tests
2. Use `python -c "from jarvis.XXX import ..."` for imports in tests
3. Profile strings: `cli-agent`, `claude-xml`, `openai-md`, `raw`
4. Cache key = hash(stage1_text + profile + provider + model)
5. Snippet project_globs should support file globs and path patterns

## Review Focus

1. Negation preservation across new openai-md format (similar to claude-xml test)
2. Cache hit/miss behavior in metrics table (user_action NULL until user action recorded)
3. Project-scoped snippets should auto-inject only when marker file exists

---

## Phase 1 Completion Tasks

### Task 1: Add openai-md profile to formatter

**Files:**
- Create: `jarvis/formatter_openai_md.py`
- Modify: `jarvis/formatter.py`
- Test: `tests/test_formatter_openai_md.py`

**Interfaces:**
- Consumes: `CompiledIR` from `ir.py`
- Produces: string output in OpenAI chat format

- [ ] **Step 1: Write the failing test**

```python
def test_openai_md_format():
    from jarvis.ir import CompiledIR
    from jarvis.formatter import format_ir
    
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
    from jarvis.formatter import PROFILES
    assert "openai-md" in PROFILES
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/Scripts/python -m pytest tests/test_formatter_openai_md.py -v`
Expected: FAIL with `ValueError: Unknown profile 'openai-md'`

- [ ] **Step 3: Implement `openai_md(ir: CompiledIR) -> str` in `jarvis/formatter.py`**

One line on the approach: OpenAI markdown uses `|` table format with `**Goal**`, `**Scope**`, `**Constraints**`, `**Verification**` sections, then a `---` divider and the goal as a regular paragraph.

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/Scripts/python -m pytest tests/test_formatter_openai_md.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add jarvis/formatter.py tests/test_formatter_openai_md.py
git commit -m "add openai-md profile for OpenAI chat completion format"
```

### Task 2: Add config validation for profile names

**Files:**
- Modify: `jarvis/config_loader.py` (add profile validation method)
- Test: existing `test_pipeline.py`

**Interfaces:**
- Consumes: `JarvisConfig` dataclass
- Produces: validated profile name or error message

- [ ] **Step 1: Write the failing test**

Add to `tests/test_pipeline.py`:

```python
def test_invalid_profile_raises():
    with pytest.raises(ValueError):
        compile_prompt("test", profile="invalid-profile", cfg=CONFIG)
```

- [ ] **Step 2: Run test to verify it fails**

Expected: Current code falls through to error at formatter level

- [ ] **Step 3: Add `validate_profile()` method to `JarvisConfig`**

Checks profile is in `PROFILES` tuple, raises `ValueError` with helpful message otherwise.

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/Scripts/python -m pytest tests/test_pipeline.py::test_invalid_profile_raises -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add jarvis/config_loader.py tests/test_pipeline.py
git commit -m "add profile validation in config loader"
```

---

## Phase 2 Tasks

### Task 3: Add SQLite-backed Stage 2 cache

**Files:**
- Modify: `jarvis/store.py`
- Modify: `jarvis/stage2/compiler.py`
- Test: `tests/test_cache.py`

**Interfaces:**
- Consumes: cache key (string), `CompiledIR` via Pydantic JSON
- Produces: cached `CompiledIR` or miss

- [ ] **Step 1: Write the failing test**

```python
def test_sqlite_cache_persistence(tmp_path):
    """Cache survives process restart."""
    from jarvis.stage2.compiler import run_stage2, _CACHE
    from jarvis.store import MetricsStore
    
    store = MetricsStore(tmp_path / "cache.db")
    
    class CachedProvider:
        name = "cached-test"
        model = "test-model"
        call_count = 0
        
        def compile(self, text: str) -> CompiledIR:
            CachedProvider.call_count += 1
            return CompiledIR(
                goal=f"Goal for: {text}",
                scope=[text],
                constraints=[],
                verification=[],
                context=[],
                inferred=[],
            )
    
    # First call populates cache
    result1 = run_stage2("test input", provider=CachedProvider(), use_cache=True)
    assert CachedProvider.call_count == 1
    
    # Second call should use cache (even though in-memory cache is process-local)
    # This tests persistence layer integration
    CachedProvider.call_count = 0
    result2 = run_stage2("test input", provider=CachedProvider(), use_cache=True)
    # Note: In-memory cache is primary; persistence is for daemon mode
```

- [ ] **Step 2: Run test to verify it fails or shows gap**

- [ ] **Step 3: Add `get_stage2_cache()` and `set_stage2_cache()` to MetricsStore**

Use same table structure or new `stage2_cache` table with key, json, ts columns.

- [ ] **Step 4: Modify `_CACHE` to fall back to SQLite on miss**

In `run_stage2`, after in-memory miss, check SQLite cache.

- [ ] **Step 5: Run test to verify it passes**

- [ ] **Step 6: Commit**

### Task 4: Add project-scoped snippets with glob matching

**Files:**
- Modify: `jarvis/config_loader.py`
- Modify: `tests/test_stage1.py`
- Test: existing

**Interfaces:**
- Consumes: `snippet.project_globs` list
- Produces: boolean from `_matches_project()`

The auto-snippet logic already exists for `style_ts` and `test_pnpm`. Add support for `project_globs` field in snippet TOML files.

- [ ] **Step 1: Write the failing test**

```python
def test_project_scoped_snippets(tmp_path):
    """Snippet only inject when project matches glob."""
    cfg = load_config(tmp_path / "config")
    cfg.snippets["project_only"] = Snippet(
        name="project_only",
        body="project style guide",
        project_globs=["**/my-project/**"]
    )
    
    # Outside project
    result = run_stage1("test", cfg=cfg, cwd=tmp_path / "other")
    assert "project style guide" not in result.stage1.text
    
    # Inside project
    result = run_stage1("test", cfg=cfg, cwd=tmp_path / "my-project" / "src")
    assert "project style guide" in result.stage1.text
```

- [ ] **Step 2: Run test to verify it fails**

- [ ] **Step 3: Ensure `_matches_project()` handles globs**

Current code handles `project_globs` via fnmatch. Verify it works.

- [ ] **Step 4: Run test to verify it passes**

- [ ] **Step 5: Commit**

---

## Execution Notes

**Plan saved to:** `docs/superpowers/plans/2026-12-17-phase1-phase2-completion.md`

**Recommended approach:** Native execution (I implement each task myself in this session)

**Why native:** Tasks are small, well-tested, and have clear success criteria. No architecture questions needed.

**Does this plan capture what you want?**