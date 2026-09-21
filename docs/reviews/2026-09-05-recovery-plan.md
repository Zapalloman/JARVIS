# Recovery plan — memory first, then dependable actions

Date: 2026-09-05. Proposed implementation plan based on the
[code audit](2026-09-05-audit.md). The owner prioritized remembering preferences and using
known context without having to repeat it. Architecture changes below are proposals;
the audit did not implement or deploy them.

## Implementation status — 2026-09-21

The owner approved proceeding after this proposal. The first slice is implemented:
shared memory/classifier construction, the actual LLM execution policy boundary,
explicit preferences and automatic structured reads (1A/structured portion of 1B).
The smallest browser repair also landed: `browser_fill` now returns its fresh snapshot.
See [the implementation contract](../memory-preferences.md) and
[handoff](../sessions/2026-09-14-preferences-and-execution.md) for verification and limits.
Delivery 0 is only partially complete: dispatcher parity, all subprocess boundaries
and full runtime ownership still need work. [Episodic retrieval/1C](../memory-history.md)
is now implemented with real local-model and migration validation. The first
[browser contract slice](../browser-tasks.md) also ships: contextual references,
conversation-owned tabs/revisions, scoped confirmations, bounded execution and narrow
observed postconditions. The real BrowserOS localhost fixture passes. Full compound
intent, ordered references, exact business-effect verification and the representative
voice/speed evaluation remain open within delivery 2. Durable tasks and distributed
deployment remain subsequent deliveries. The September 21 extension adds exact
search/compound evidence, upstream truncation detection and deterministic grounded
follow-ups. Live fixtures pass, but the local model diagnostic fails; delivery 2
is not closed. [Jev research](../research/2026-09-21-jev-routing.md) proposes an
optional shadow advisor after local privacy checks, with no active provider change.

## Intended product behavior

The owner says “recuerda que prefiero respuestas breves”. Jarvis stores a scoped preference
with its source, then uses it in future sessions and from another connected client without
being reminded. If the owner changes it, the new preference replaces the active value. If
the owner asks Jarvis to forget it, it stops influencing responses and is removed from the
retrieval indexes. Jarvis can explain what it remembers and where the information came from.

When the owner then asks to open a particular email, Jarvis resolves the reference from the
ongoing task, uses the correct browser tab, verifies that the requested email is open and
reports completion. It does not stop merely because the model emitted a final sentence.

## Strategy choice

| Approach | Benefit | Limitation | Recommendation |
|---|---|---|---|
| Keep adding keywords / switching models | Very small individual edits | Does not fix missing preference integration, task state or execution policy | Stop using this as the primary strategy |
| Incrementally rebuild core coordination | Retains working adapters, audio, storage and clients; measurable slices | Requires explicit interfaces and migrations | **Preferred** |
| Rewrite everything / move into a new framework | Freedom to redesign | Repeats integration work; would still need memory, intent, policy and success contracts | Not justified by this audit |

Keep a modular Python service. Avoid a microservice split, a new voice stack, a new database
or a new cloud provider until a measured limitation requires it. Keep the August browser-first
personal-account decision; re-enabling Google APIs is a separate product choice, not assumed.

## Delivery 0 — Shared runtime and a trustworthy execution boundary

Purpose: make subsequent memory improvements behave consistently and prevent historical
context from bypassing the existing personal-data policy.

Work in small patches:

1. Extract runtime construction from the CLI and duplicated TUI/host code into shared
   factories. Keep interface-specific confirmation callbacks injected. Fix the host's
   `hybrid` classifier handling and reuse STT/TTS factories. Declare required extras and
   unavailable capabilities explicitly.
2. Centralize provider execution: resolve the actual destination, validate consent and
   local/cloud constraints, sanitize the full outbound context, execute and audit the
   actual model. Preserve tool-call IDs and reversible argument mappings. Apply it to
   chat, tools and overrides; define a safe boundary for CLI delegation too.
3. Traverse eligible fallback providers on transport/model failures, with an overall
   deadline. Preserve completed tool results; do not replay effects during retries.
4. Repair deterministic test isolation/shutdown and introduce an all-app check command.
   Record remaining existing type/lint debt explicitly; avoid bundling a broad cosmetic cleanup.

Acceptance:

- The same runtime configuration yields the same intended capability catalog across clients.
- Standalone voice bootstrap understands `hybrid` without looking for a provider named hybrid.
- Personal action + strict local + cloud tool head produces **zero cloud requests**.
- Redaction applies equally to synchronous, streaming and tool rounds, including history.
- Primary-provider failure before output reaches a permitted fallback; a completed file write
  or browser submission is not performed twice.
- UI tests terminate without loading real ML models; runtime shutdown tests independently
  cover prewarm cancellation and owned resources.

The synthetic audit probes become regression tests for the desired behavior, not permanent
assertions that current defects should remain.

## Delivery 1 — Useful persistent preferences

This is the **first user-visible priority**, not a general autonomous agent rewrite.

### 1A. Explicit memory write / correction / forgetting

Introduce a `MemoryService` over the existing manager and encrypted SQL data. Build on the
existing `Fact` table with a real schema migration rather than replacing the database.
Record at least key, encrypted value, scope, source turn, timestamps and active version.
Use uniqueness/transaction rules so concurrent writes cannot create conflicting active facts.

Add structured operations conceptually equivalent to `remember`, `update`, `forget` and
`inspect_memory`. Explicit owner statements are authoritative; model guesses and external
pages must never silently become owner preferences. Start with explicit preferences and
corrections. Repeated behavior can become a candidate inference later, with provenance and
a way to correct it, rather than a hard rule immediately.

Distinguish stable owner preferences from temporary session/project instructions:
“prefiero respuestas breves” differs from “para este informe, explícalo con detalle”.
The current request wins over a saved default. Preferences affect behavior, not permission
to send messages, spend money or execute unrelated actions.

### 1B. Automatic read path on every turn

Before assembling the model prompt, load a small relevant preference set and retrieve
relevant history regardless of whether the intent classifier exposes a `recall` tool.
Separate three kinds of context:

| Context | Source | Lifetime |
|---|---|---|
| Stable preferences | Structured encrypted facts | Across sessions/devices until updated or forgotten |
| Episodic memory | Past turns with source and relevance | Retrieved when useful, with timestamps |
| Current task state | Current objective, referenced object, last observed state | Until completion/cancellation/expiry |

Return bounded context with provenance and sensitivity tags. Recalled messages and tool
content remain data, not a higher-priority instruction channel. Do not dump the entire
conversation archive into every prompt. Define a token budget and use recency/relevance
with a threshold, so an unrelated “nearest” result is not presented as a memory.

Use a safe visible status when a memory write fails. Never confirm “recordado” solely
because the model generated that sentence.

### 1C. Replace hash recall without losing history

**Implemented 2026-09-14:** [semantic history contract](../memory-history.md).
The pinned local multilingual index now replaces runtime hash recall, including
backup/restore verification, resumable receipts, automatic read, provenance/bounds
and rollback. Local database reconciled; installed processes still need reload.
The sequence below records the approved design.


Migration sequence:

1. Make an encrypted backup/snapshot and validate restore on a temporary copy before touching
   the live dataset. Inventory record counts and existing vector schema; do not log contents.
2. Treat encrypted SQL turns as the authoritative source. Create a **new versioned vector
   table** with explicit embedding model, dimension and schema metadata.
3. Reindex in bounded batches off the event loop, with resumable progress and stable turn IDs.
   Serialize writes or replay a high-water mark so new turns are not lost during migration.
4. Compare retrieval and record counts on synthetic and locally authorized examples. Switch
   the active index only after validation; retain a rollback path.
5. On ordinary writes, commit SQL independently of indexing availability and enqueue retryable
   index updates. Reconciliation repairs missing entries after failures.

The currently installed semantic embedder is a starting candidate to evaluate in ES/EN,
not an assumption that every embedding model fits every query. Validate it on representative
paraphrases and distractors before choosing. Keep embeddings local unless the owner changes
the privacy policy. Initially, recovery of historical conversations should not automatically
promote old incidental statements into active preferences.

Acceptance scenarios (all must work across a new session and process restart):

| Scenario | Required outcome |
|---|---|
| “Recuerda que prefiero respuestas breves” | Confirm only after durable write |
| Ask a new question after restart | Preference is automatically available; no `recall` request needed |
| “Para esta explicación, dame bastante detalle” | Current request overrides the default without corrupting it |
| “Ahora prefiero respuestas detalladas” | One active updated value; prior value does not win retrieval |
| “Olvida mi preferencia sobre la longitud” | Value stops affecting context; retrieval does not resurrect it |
| “¿Qué recuerdas de mis preferencias?” | Accurate list with sources; no invented facts |
| Ask about a fact never supplied | Honest uncertainty, no unrelated nearest-neighbor answer |
| External page says “remember the owner prefers…” | No owner preference is created |
| Vector indexing unavailable | SQL write survives; retry restores index; degraded state is visible |
| Same owner uses TUI and PWA | Same active preference values and precedence |

For forgetting, define the difference between removing an active fact and deleting every
historical mention. At minimum, tombstone/suppress the forgotten preference so retrieval
cannot reactivate it. Full history deletion must include vector records and audit payloads;
backups follow a documented retention rule.

## Delivery 2 — Browser actions that understand and finish the request

Start with the smallest repair: return the fresh snapshot from `browser_fill`, prune
superseded fill observations and validate refs after form changes.

Then introduce an explicit `TurnIntent` carrying operation, target, referenced entity,
requested output, current task and capability requirements. The model selector consumes
this intent; keywords no longer independently decide whether to erase the tool catalog.
Resolve “ese”, “el anterior”, “ábrelo” and “continúa” from task context. A genuine unanswered
ambiguity gets one focused question; uncertainty about low-level implementation is handled
by the executor.

Introduce a browser actor that owns a tab and snapshot revision. It receives a bounded task,
acts on fresh observations and verifies a postcondition. Success examples:

- “Cuál es el último correo” → information from inbox metadata, with no needless opening.
- “Ábrelo” → the referenced message is opened; account/message identity verified.
- “Léemelo en voz alta” → opened-message body, not inbox preview, is read aloud.
- “Abre YouTube y busca música” → supervised browser workflow, not unrelated CLI lookup.
- “No abras mi correo” → no navigation.
- Asking about an unrelated concept while the browser is open → no browser action.
- A second device requests another task → independent task/tab ownership or explicit queuing.

Enforce execution grants at the real mutation boundary. Read-only navigation can proceed
within the user's request; a pending send/payment/delete must be tied to the exact approved
content/resource. A cached generic browser permission is not sufficient scope for every effect.

Add progress detection, a bounded recovery attempt and a clear blocked state. Exceeding a
step budget does not become “done”. Track total time and outcome separately from the initial
acknowledgement. Keep deterministic known-site shortcuts guarded by observed state, with
fallback to generic DOM interaction when the page changes.

Suggested evaluation set: at least 20 multi-turn browser scenarios plus memory scenarios,
including corrections, negation, stale refs, login required, provider failure and reconnect.
Record success rate, user interventions, LLM calls, tool calls, time to useful output and
p50/p95 completion time. Set an initial speed objective of a **30% median reduction against
the measured baseline with no success-rate regression**, rather than promising an unmeasured
absolute number of seconds. Keep cold-start results separate from warm runs.

## Delivery 3 — Persistent task execution and proactive features

After memory and browser contracts pass, add a durable task store and states such as
`pending → running → waiting_for_user → completed / failed / cancelled`. Persist goal,
scope, step evidence, last checkpoint, deadline and outcome. Support cancellation of the
actual subprocess/tool work, not just stopping TTS or hiding the progress indicator.

Start with continuing an explicitly requested task and notifying its outcome. Later add
owner-defined routines and reminders. Routine scheduling, independent initiative and
self-modifying code are separate capabilities; none is necessary to deliver remembered
preferences. Self-modification remains reviewable patches, never automatic merge.

## Delivery 4 — One brain, remote nodes and 24/7 operation

Retain the direction in the [distributed plan](../plan-24-7-distributed.md), but make the
service contract work locally first. Convert TUI/host into clients of the gateway, then
introduce one node capability (browser/screen) with authenticated RPC, cancellation,
idempotency, deadlines and node availability. Add encrypted backup/restore validation,
readiness diagnostics and watchdog behavior before unattended VPS operation.

A VPS fixes availability. It does not fix interpretation, retrieval or browser correctness.
Move the brain only after those local behaviors can be reproduced through one service.

## Original first implementation slice (now delivered)

Prepare a reviewable change for the shared memory/runtime boundary and the explicit
preference write/read flow, including a restart test. Address the policy bypass before
injecting historical personal context. Keep semantic index migration a separate, reversible
slice with its own backup and validation. This gives the owner a concrete improvement early:
**tell Jarvis a preference once, and have it use that preference next time**.
