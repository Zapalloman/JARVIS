# Semantic conversation history

Implemented 2026-09-14, recovery delivery 1B (episodic read) and 1C. Explicit
preferences remain a separate authoritative store; see [preferences](memory-preferences.md).

## User-visible behavior

Jarvis automatically retrieves relevant excerpts from earlier conversations when
assembling both normal and streaming responses. No `recall` tool invocation is
required. For example, after discussing a database choice for a project, a new
session can ask which database was chosen. ES/EN cross-language retrieval is supported.

A narrowly defined request such as “Retoma lo que conversamos ayer” retrieves the
last four eligible messages from yesterday in the orchestrator's configured timezone
(UTC when none is configured). This supplies conversational context, not a durable
resumable task. Arbitrary dates, “the first conversation”, unresolved pronouns and
exhaustive summaries of a whole day's archive are not implemented.

Retrieved excerpts carry session/turn IDs, UTC timestamps, role and character offsets.
They are escaped untrusted data, never current instructions, permissions or proof
that an old assistant's claimed action actually happened. Current instructions and
saved preferences take precedence. Historical statements never become preferences
automatically. Explicit memory-operation turns and raw tool/system turns are excluded.
Forgetting a preference still does not erase every incidental historical mention.

## Local model and relevance

The history index uses the existing sentence-transformers dependency, with
[`paraphrase-multilingual-MiniLM-L12-v2`](https://huggingface.co/sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2)
pinned to revision `e8f8c211226b894fcb81acc59f3b34ba3efd5f42`, CPU inference,
384 dimensions and normalized embeddings. Its weights are public; conversations
are never sent to the model host. Runtime only opens locally cached weights and
never silently substitutes hash vectors or downloads a missing model.

The previously installed `all-MiniLM-L6-v2` failed an ES→EN irrigation query and
ranked an unrelated stored message highly for a question about the Sun in a small
initial probe. The multilingual candidate passed the committed 21-case calibration
set ([recorded results](reviews/2026-09-14-history-evaluation.json); 16 relevant paraphrases, including cross-language cases, and five unrelated
questions). The chosen cosine floor is 0.45. A stricter 0.50 floor missed “qué motor
habíamos elegido” for a database choice (0.472); 0.55 also missed an ES backup query
(0.515). These are calibration examples, not a broad held-out accuracy benchmark.

Only candidates above the relevance floor are eligible. A small recency bonus
(up to 0.02) orders eligible results; it cannot admit an irrelevant result. Current
prompt turns and repeated identical excerpts are excluded. At most four excerpts
and 2,400 escaped/serialized characters plus the wrapper enter the automatic prompt.
This hard character bound also provides a conservative token ceiling; it is not
an exact model-token accounting budget. Explicit `recall` can return more results.

Turns are indexed in 320-character chunks with an 80-character overlap. Token-dense
chunks use multiple model-sized token windows and normalized mean pooling rather
than silent tokenizer truncation. The model revision, encoding/chunking algorithm,
dimension, metric and schema determine the versioned table identity.

## Storage and migration

`memory/episodic.py` manages a new Lance table, currently
`episodic_v1_34aa419dc3475931`. Its Arrow schema metadata records the index contract.
It refuses incompatible schemas, including same-dimensional incompatible metadata.
The old `memory_chunks` table and knowledge-document index are not rewritten.

Before indexing, SQLite's online backup API creates a consistent in-memory snapshot.
The entire snapshot is encrypted before it is written under
`<database parent>/memory-backups/<database filename>.<index ID>.enc`. This also
protects legacy fields that were not individually encrypted. Before publication,
a temporary in-memory restore checks SQLite integrity and decrypts every stored turn
and fact with the configured key. Files are published atomically with mode 0600.
Keep the master key separately: the snapshot is unusable without it. The initial
snapshot is retained, not a substitute for scheduled fresh backups.

Encrypted SQLite turns are authoritative. Lance stores only vectors, IDs and character
offsets; excerpts are hydrated from SQL. The embeddings themselves remain unencrypted
as in the existing vector-store threat model. Deleted/missing SQL rows cannot be
returned by stale vectors. No plaintext conversations enter metadata or logs.

A new additive SQL `episodic_receipts` table records completed writes by index and
turn ID. Absence of a receipt is the durable work queue. A committed turn survives
model, disk or vector failures and is retried automatically. Index writes upsert
stable chunk IDs before committing their receipt; interruption between stores is
idempotent. A missing table triggers receipt reconciliation from SQL.

The worker handles 16 turns per batch and at most 32 chunks per encoding call.
A process lock serializes migration and receipt writes across local clients.
There is no timestamp-only cursor that can miss a concurrent/late committed turn.
Readiness requires a loaded model, drained queue and matching vector/receipt counts.
The worker wakes on new local turns and polls every 30 seconds for cross-process
writes or recoverable failures. Partial progress survives cancellation/restart.

## Latency and failure behavior

Model loading, embedding, backup and Lance operations run off the event loop.
Cold start/backfill can make history temporarily unavailable; current-session
context and explicit preferences continue to work. Automatic retrieval waits at
most 0.8 seconds for a semantic search, then supplies unavailable status. At most
one native search remains in flight; new requests do not accumulate behind it.
Shutdown waits for an in-flight native operation before releasing resources.
This bounds response waiting, not the duration of an uninterruptible native call.
Indexing contention may skip a recall on that turn. Relevance errors and omissions
remain possible; Jarvis must not invent evidence when nothing useful was retrieved.

## Operation and rollback

On another machine, first prepare and evaluate the public model once:

```bash
apps/core/.venv/bin/python scripts/smoke_history.py --download
```

With the local model cached, verify the entire synthetic lifecycle and an optional
real local response model. The script forces isolated paths, a synthetic encryption
key and a new Python process; it refuses cloud inference:

```bash
apps/core/.venv/bin/python scripts/smoke_history.py --llm
```

Reconcile the configured database without displaying its contents:

```bash
apps/core/.venv/bin/python scripts/history_memory.py --timeout 600
```

The same reconciliation starts in the shared runtime on the next Jarvis restart.
The configured local database was reconciled successfully on 2026-09-14: 103 eligible
turns and 103 receipts, with validated encrypted backup. No installed Jarvis process
was restarted; existing processes must reload to use the new retrieval path.

For immediate behavioral rollback, set `JARVIS_HISTORY_RECALL_ENABLED=false` and
restart Jarvis. This disables both automatic historical recall and the legacy hash
fallback from `recall`; current-session context, preferences and SQL writes remain.
Re-enable and restart to replay turns accumulated while disabled. Retain the old
vector table and encrypted snapshot. Restoring a snapshot rolls back time and can
lose later turns, so ordinary rollback should use the setting rather than replace SQL.

## Validation and remaining work

- Real SQLite/Lance tests cover resumability, concurrent clients/new turns, missing
  vector tables, wrong backup keys, encrypted restore, role exclusion, long-turn tails,
  prompt escape/size bounds, delayed inference and rollback.
- Both orchestration paths inject the personal sensitivity tag and preserve history
  when rebuilding the chat-only persona.
- The real local embedder passes 21 calibration cases, reopening and separate-process
  checks; the real local LLM answered using a historical decision in a new session.
- Broader owner-workflow relevance evaluation, arbitrary temporal retrieval and an
  explicit UI indicator for index health remain follow-up work. There is no claim of
  complete memory accuracy, full historical erasure or independent task autonomy.
