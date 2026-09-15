# Session handoff — conversation-owned browser task contract

## Date / Date range
2026-09-15, America/Santiago.

## Phase / sub-phase
Owner-approved recovery delivery 2, first interactive browser execution slice.

## Goal of this session
Continue the approved work after persistent preferences and semantic history.
Address confused browser references, global tab ownership, repeated observations,
unverified completion and generic effect consent before pursuing durable autonomy.

## What was done
- Added a conservative ES/EN `TurnIntent`, consumed before modality routing.
  Explicit negation and ungrounded references receive a controlled response in
  normal and streaming paths, without asking a response model to choose an action.
- Added a per-conversation browser actor: owned tab, selected entity, observation
  revision, outcome evidence, deadline, step/failure budgets and cancellation state.
- Added `browser_select` to gateway/CLI/TUI tool registration; grounded “open it”
  and “read it” follow-ups keep the selected item instead of reopening an inbox.
- Dispatcher browser calls require conversation identity and an active task.
  Click/fill validate refs, elements, URL and link destination before effects.
  Unknown controls require individual confirmation; cached consent cannot cover
  future effects. A changed page/form during approval blocks execution.
- Scoped new-tab handling and popup adoption; no adoption of arbitrary owner tabs.
  Reused action snapshots/post-action listings; removed duplicate new-tab navigation.
- Transport retries reads only. Mutation timeouts/lost responses become uncertain
  instead of replaying clicks. Model-round exhaustion cannot report partial success.
- Browser tool catalog is enforced at dispatch. Browser turns retain tools with
  model overrides, retain the requested provider, avoid realtime CLI delegation
  when supervised, and bypass the unverified acknowledgment-only bridge path.
- Browser context is escaped/untrusted and classified personal-sensitive. Browser
  audit payloads store digests; browser tool/reply logs omit payload contents.
- Added real BrowserOS localhost smoke, actor/transport/orchestrator regressions,
  feature contract, progress/known-issue updates and regenerated project index.
- Parent commit: `b188df6` (semantic history). This handoff ships with the browser commit.

## Decisions taken in this session
Keep the existing Python orchestrator/MCP adapter and introduce an in-process actor,
without a new framework or database. Use conservative evidence checks and report
blocked results where a general postcondition is not yet implemented.

Live BrowserOS uses a changing nonce in its trust wrapper and omits anchor hrefs
from accessibility snapshots. Normalize only the nonce when comparing approvals;
use fixed read-only DOM inspection for unique hrefs and recheck before clicking.
Arbitrary model-written JavaScript remains unavailable.

The 90-second execution budget excludes conversation-lock waiting and earlier
routing. Shared transport operations queue in one process; this is not a cross-node
lock. The user approved implementation, not a service deployment. No Jarvis service
restart, owner-account send/payment/delete, commit push or deployment was performed.

## What is NOT done (carry-over)
- Full delivery 2 evaluation: 20+ representative multi-turn Gmail/YouTube tasks,
  real model + microphone/TTS, p50/p95 and success/intervention baselines. No measured
  30% speed improvement is claimed.
- Ordered references (“previous/next”), broad compound intent, generic business
  postconditions, independent signed-in account verification and complete structured
  send/payment/delete approval payloads. See [limits](../browser-tasks.md).
- Browser state survives MCP reconnect, not Jarvis restart. Actors expire after
  30 minutes idle; detached/expired tabs are not automatically closed. Concurrent
  processes and standalone host catalog parity remain open.
- Durable task store/resumption, actual remote cancellation, proactive routines,
  unified clients and unattended 24/7 operation remain later deliveries.
- Existing lint/type debt and PWA build remain outside this slice.

## How to retake
1. Read [browser contract](../browser-tasks.md) and [recovery plan](../reviews/2026-09-05-recovery-plan.md).
2. `make test-all`; `apps/core/.venv/bin/python scripts/smoke_browser.py`.
3. Reload the gateway/TUI to load this code and the prior memory improvements.
4. Rerun ST-25/ST-26 on the actual model/voice path. A lost in-flight action must
   trigger inspection, not blind replay. Do not kill a browser with unrelated work.
5. Collect representative task metrics and fix intent/verification gaps before
   marking delivery 2 complete or starting durable autonomous execution.

## Risks / surprises
- URL/ref verification is structural. It does not establish arbitrary business
  success or prove that a web link has no hidden JavaScript/server-side effect.
- Form observation in approval is capped at 12,000 characters. Long/complex forms
  need dedicated payload extraction; existing heuristics are not unattended authority.
- External page changes can still race the final check and the actual action.
- Extracted body is nonempty text on the expected page, not a semantic completeness
  proof. Gmail route support is conservative and excludes some alternate layouts.
- The browser process may remain open after smoke; cleanup only targets synthetic
  localhost tabs whose current URLs still match the fixture.

## Tests / validation status
- Python suites: **core 1,011 passed / 5 skipped, host 167 passed, TUI 111 passed**
  (**1,289 total**). The pre-existing timeout-mock coroutine warning remains.
- Core mypy baseline remains 49 errors in 19 files; newly added browser/intent files
  and focused actor tests pass. All changed Python files pass Ruff.
- Real BrowserOS smoke passes: own tab, select/open/read, separate conversation,
  MCP reconnect. Final warm adapter sample 0.321 s open / 0.058 s reference open.
  This test uses no model, microphone, TTS or owner account and is not a speed benchmark.

## Smoke tests pendientes (gate para avanzar)
- ST-29 — synthetic localhost BrowserOS contract: passed 2026-09-15.
- ST-25/ST-26 — rerun on current implementation before delivery 2 is marked complete
  and before advancing to delivery 3. Historical results are not fresh validation.

## Token / time budget used
No explicit token budget requested.
