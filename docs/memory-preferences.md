# Persistent preferences — first recovery delivery

Implemented 2026-09-05–2026-09-14, following the owner-approved
[recovery plan](reviews/2026-09-05-recovery-plan.md). Restart the running Jarvis
process/client to load the changes. The development work did not restart the
installed service or migrate the owner's live database.

## Use

| Owner request | Behavior |
|---|---|
| “Recuerda que prefiero respuestas breves” | Save the explicit statement, then confirm the committed write |
| Start another conversation and ask a question | Load saved preferences automatically before routing |
| “Ahora prefiero respuestas detalladas” | Resolve the existing subject and replace its active value |
| “¿Qué recuerdas de mis preferencias?” | Read the actual store, without asking an LLM to invent a list |
| “Olvida mi preferencia sobre la longitud” | Remove its active value and keep a content-free tombstone |
| “Solo para esta conversación, recuerda que prefiero respuestas breves” | Store a session default without replacing the global default |
| “Para esta explicación dame bastante detalle” | Current request takes precedence without a persistent write |

English commands such as “Remember I prefer concise answers”, “I prefer detailed
answers”, “List my preferences” and “Forget my preference about response length”
are also recognized. This delivery handles one explicit preference per request.
It does not infer permanent preferences from browsing, documents or repeated behavior.
Unrecognized phrasing may need an explicit “Recuerda que…” request.

CLI, TUI, host voice and gateway use the same memory/classifier factories and
the same conversation boundary. They share preferences **when configured with
the same SQL database and master key**. A remote PWA uses the gateway's memory;
separate databases on separate machines are not automatically synchronized.

## Storage and authority

`PreferenceStore` builds on the existing encrypted `Fact` table. A new partial
unique index covers only the reserved `preference:` namespace. Startup creates
that index idempotently for old databases; legacy facts, duplicates and encrypted
turns are preserved. No embedding table is rebuilt by this migration.

Values and readable subject labels are encrypted. Indexed keys are hashes of
normalized subjects, not plaintext subjects. The encrypted versioned payload
records the active value/version; the row records scope, update time and source
turn ID. SQLite writes acquire the write transaction before reading/updating,
so concurrent clients cannot create two active rows for the same subject key.

The LLM resolves the subject and, for a correction, its existing ID. **It does not
author the stored value:** the value comes directly from the current owner's
message. Extra generated fields are ignored. This addresses a failure observed
with the real local model, which copied an old value during correction despite
being asked to quote the new one. General tools and external page content have
no entry point that can invoke the preference mutation flow.

There are at most 20 active preferences per scope, 500 characters per value and
80 per label. Global and current-session values are bounded and included as data
alongside provenance, not interpolated into the system persona. Current requests
win over defaults; session preferences win over global defaults. Saved preferences
cannot grant tool permissions or disable confirmation rules.

Preference commands and their confirmations use dedicated encrypted turn roles
excluded from normal chat history and vector indexing. A forgotten preference's
active label/value is removed from its fact payload. This prevents explicit memory
operations from reintroducing old values through recall. It is **not deletion of
every historical mention**: ordinary conversations, tool logs and backups have
their existing retention behavior. Full history erasure is a separate operation.

## Execution prerequisites included

The router now supplies a policy-enforcing provider facade for actual chat,
streaming, tool rounds, model overrides and bridges. Historical conversation and
preference messages carry personal sensitivity. Unknown/private tool observations
raise sensitivity again before the following inference call.

Strict-local mode excludes cloud providers for personal context, including the
tool provider chain. When strict-local is disabled, cloud execution still requires
consent, redaction and a configured zero-retention provider. These are configuration
claims, not independent verification of a provider's retention practices.
Redaction preserves tool IDs, reasoning and JSON arguments, with a shared reversible
map across the whole request. Redacted streaming responses are buffered to avoid
partially emitted placeholders.

Transport/model failures can use eligible fallback providers, preserving completed
tool results. After execution starts, unconsented cloud destinations are skipped;
this avoids a retryable consent exception that could make a client repeat the whole
turn and its effects. Native streaming only retries before content has been emitted.
Inference has a 45-second per-attempt and 90-second overall request limit. These
limits apply to each inference call, not a durable whole-task deadline. Personal
requests cannot use the old ungoverned realtime/coding CLI delegation path; that
path needs its own policy contract before accepting personal context.

The current local configuration has strict-local enabled, so introducing personal
memory can change which model answers. No privacy settings were weakened to make
the smoke test pass. Dispatcher catalogs, full runtime unification, task state,
browser ownership and all incidental subprocess paths are not claimed complete.

## Verification

```sh
make test-all
apps/core/.venv/bin/python scripts/smoke_preferences.py
```

The first command runs all three Python app suites against temporary data, with
remote ML downloads disabled and per-suite deadlines. Logs remain in the printed
temporary directory. The second calls only configured **local** providers, uses
a temporary encrypted database and tests save, runtime reopen, automatic use,
correction and forgetting. It never loads the owner's saved memory or invokes
browser/account tools. Local model output remains probabilistic; a passing smoke
is evidence for these scenarios, not a guarantee for every preference formulation.

The initial successful local smoke measured approximately 0.8–1.3 seconds per
inference-backed operation. This is a small warm local sample, not a latency
benchmark or a BrowserOS speed claim. Unit/integration tests also cover a separate
Python process reading the encrypted database, concurrent writes, scope isolation,
legacy migration, forged model values, cloud blocking, reversible tool metadata,
and fallback before versus after streaming output.

## Next work

Historical semantic recall was subsequently replaced by the versioned local index
in [semantic conversation history](memory-history.md), including validated encrypted
backup, resumable SQL reindexing and rollback. Preferences remain authoritative;
historical excerpts do not automatically become saved preferences.

This delivery also repairs `browser_fill`: it returns the already-produced fresh
snapshot with the standard untrusted wrapper, and snapshot pruning includes fill
results. No redundant snapshot request is added. Contextual browser intent,
per-task tab ownership and verification that an action actually finished remain
the next browser work. No mail/account actions were exercised during this delivery.
