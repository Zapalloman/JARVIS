# Session handoff — Phase 2.6a / Ambient session core

## Date
2026-05-08

## Phase / sub-phase
Phase 2.6a — Ambient session core (`jarvis_core/ambient/`)

## Goal of this session
Implement the brain-side of ambient/meeting mode: rolling transcript window,
anti-injection trigger detection, and routing policy hook. No hardware required.

## What was done

### Files added

| File | Purpose |
|------|---------|
| `apps/core/src/jarvis_core/ambient/__init__.py` | Package exports |
| `apps/core/src/jarvis_core/ambient/session.py` | `AmbientSession` + `TranscriptSegment` |
| `apps/core/src/jarvis_core/ambient/triggers.py` | `AmbientTriggers` + `AmbientTriggerEvent` |
| `apps/core/src/jarvis_core/ambient/policy_hook.py` | `apply_ambient_policy` |
| `apps/core/tests/ambient/__init__.py` | Test package |
| `apps/core/tests/ambient/test_session.py` | 28 tests for AmbientSession |
| `apps/core/tests/ambient/test_triggers.py` | 16 tests for AmbientTriggers |
| `apps/core/tests/ambient/test_policy_hook.py` | 6 tests for apply_ambient_policy |

### Files modified

| File | Change |
|------|--------|
| `docs/smoke-test-diary.md` | Updated ST-09 with correct API + marked ✅ |

## Design summary

### `AmbientSession` (`session.py`)
- `add_segment(TranscriptSegment)` — appends to rolling `deque`, trims to `max_tokens` budget.
- Budget = chars / 4 (rough token estimate). Always keeps ≥1 segment even if it exceeds budget.
- `answer_now(question)` — calls `LLMProvider.chat()` with transcript context in `<transcripcion>` tags.
- `summarize_window()` — 3-5 bullet summary via LLM.
- `followups()` — numbered list of action items, parsed and returned as `list[str]` (max 5).
- `close()` — clears deque and marks inactive. No persistence (caller's responsibility).

### `AmbientTriggers` (`triggers.py`)
Anti-injection gate (ADR 0011):
- `process_segment(text, *, is_owner, hotkey_active, t_start)` → `AmbientTriggerEvent | None`
- `is_owner=False` → **always returns None**. Non-owner speech is never an instruction.
- `is_owner=True` + hotkey → `kind="hotkey"`
- `is_owner=True` + name match (case-insensitive whole word) → `kind="name_mention"`
- `trigger_now(question)` → `kind="api"` (programmatic, from trusted source)

### `apply_ambient_policy` (`policy_hook.py`)
- Takes any `Classification`, returns a copy with `sensitivity="personal-sensitive"`.
- Preserves `difficulty`; prepends `[ambient]` to `rationale`.
- Caller injects this between classifier output and router input when in ambient mode.

## What is NOT done (carry-over → 2.6b)

- `apps/host-client/ambient/` — audio capture (PipeWire loopback + mic), diarization,
  transcript stream to core.
- TUI integration — ambient pane with live transcript and recording indicator.
- Persistence — encrypted transcript at rest (opt-in per session).
- Manual smoke test — deferred to Hub PC (see `docs/smoke-test-diary.md` ST-09).

## How to retake

1. Read this handoff.
2. Next: **2.6b — host-client/ambient/** (audio capture + diarization + TUI pane).
   Alternatively, pivot to **Phase 3** (capabilities) if 2.6b is deprioritized.
3. The ambient module integrates into the voice loop (`apps/host-client/loop.py`)
   via an `AmbientSession` instance shared with the trigger detection path.

## Tests / validation status

- 46 ambient tests: ✅ `46 passed in 0.59s`
- Full core test suite: not re-run (no uv on notebook) — no changes to existing files
- Manual smoke: deferred

## Token / time budget used
~45 min active. Within M estimate.
