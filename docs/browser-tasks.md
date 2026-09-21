# Conversation-owned browser tasks

Implemented 2026-09-15, extended 2026-09-21, as delivery 2 slices of the
[recovery plan](reviews/2026-09-05-recovery-plan.md). This is bounded interactive
execution in the existing orchestrator, not a persistent autonomous scheduler.
Restart the gateway/TUI to load the implementation. No running Jarvis service was
restarted during development.

## Behavior

- A conservative ES/EN `TurnIntent` separates explicit operations, negation,
  contextual references and explanations. “No abras mi correo” performs no action.
  “Ábrelo” needs one previously observed selected element; otherwise Jarvis asks
  which item. “El anterior/siguiente” currently asks for a name because an ordered
  result set is not yet tracked. An open browser does not make all later chat browser work.
- `browser_select` records an observed item without clicking. The model can identify
  inbox metadata first, open that item on the next turn, then extract its opened
  content. A unique full element label explicitly named in the answer can also
  establish the referent; ambiguous summaries cannot.
- One actor per conversation owns a tab, URL, observation revision and target.
  `vN:eN` references identify the exact observation. Old/unknown refs, changed
  elements, changed link destinations, missing tabs and externally changed URLs
  are rejected before acting. Starting a new explicit task clears the old target.
- Browser tasks expose browser tools, `get_time` and `recall`. A model cannot invoke
  tools outside the advertised catalog. Browser requests do not use the real-time
  CLI delegation path, including when an explicit model override is present.
- Actions return their fresh observation. On a later turn, one fresh view is added
  before planning because SQL conversation history does not store tool snapshots.
  Clicks reuse their post-action tab listing. Opening a new tab avoids an immediate
  redundant navigation to the same URL.

## Evidence and limits

Completion uses observed state: an inspection needs a fresh snapshot, navigation
needs an observed URL, and reading needs nonempty extracted text from the expected
opened target. Recognized Gmail inbox URLs cannot be treated as message bodies.
Search completion checks the exact query parameter on the expected origin/results
path (YouTube or a supported explicit-URL search endpoint), rejecting wrong domains,
substrings, fragments and duplicate parameters. These
are narrow structural checks, not a semantic judge of every sentence in the reply.

Compound open-and-read requests require both navigation and reading. Opening the
latest item requires item-navigation evidence, rather than just an inbox snapshot.
Explicit URL requests must finish on the owner's URL, rather than whatever address
the model supplied. BrowserOS's own truncation footer and Jarvis's extraction cap
both prevent a partial body from being counted as a complete read.

An explicit initial URL is opened before model planning. Grounded single-step
“open it” uses the fresh matching link directly; “read it” on the selected opened
page extracts and quotes the body directly. These paths still enforce actor checks,
confirmation and the full response policy, while avoiding unnecessary model rounds.
Unknown generic multi-step browse goals remain unverified. The resolver does not
fully represent arbitrary compound goals, ranked results or corrections. Gmail's
message-route guard supports known `#inbox|sent|all|starred|important|spam|trash/id`
routes; alternative search/thread routes need dedicated validation. URL/ref checks
are not independent verification of the signed-in account identity. Page changes
between a check and an action remain a browser API race.

A turn has a 90-second execution deadline, at most 12 tool operations and stops
after two failures. The existing model-round budget also applies. Budget exhaustion
cannot turn a partially successful action into “done”. Transport recovery retries
reads once; clicks, fills, navigation and new-tab actions are never blindly replayed
after a lost connection or timeout. Cancellation releases the task lock, but an
already dispatched browser effect may still have happened. Refresh and inspect it
before repeating. The deadline starts after acquiring the conversation turn lock;
queue waiting and earlier routing are not included.

State is process-local, capped at 256 actors and expires after 30 minutes idle.
It does not survive a Jarvis restart or coordinate different processes/devices.
Independent conversations in one process use independent tabs; operations queue
on a shared transport lock. `browser_close` detaches its task state without closing
someone else's browser. Abandoned tabs require manual cleanup. The standalone host
still has its historical smaller tool catalog; gateway/TUI have the new selector.

## Effect confirmation and external data

Observed ordinary HTTP(S) links and identified search controls can execute within
the current request. Other clicks/fills require a fresh confirmation containing
operation, URL, revision, arguments and the observed form. A generic consent flag
or cached browser grant cannot authorize them. The confirmation is marked dangerous
so the session cache cannot reuse it. A changed form while awaiting approval blocks
the action; ambient calls cannot provide this confirmation.

The installed BrowserOS snapshot omits link destinations. A fixed read-only DOM
inspection obtains uniquely labeled anchors and rechecks their destination before
clicking. No model-written JavaScript is exposed. Ambiguous links or unavailable
hrefs fall back to explicit confirmation. Link heuristics cannot prove the absence
of arbitrary website JavaScript/server effects. The form snapshot is bounded to
12,000 characters; complete recipient/body/resource extraction and verified
send/payment/delete outcomes still require dedicated adapters. Do not treat this
slice as unattended financial or messaging automation.

Page text, selected labels and context are escaped and marked untrusted. Browser
context/tool outputs carry personal-data sensitivity through the LLM execution
policy. Browser tool audit payloads contain digests instead of page/form plaintext;
new browser logs record operation counts, status and duration without their content.

## Validation

Run `make test-all` for the three Python apps and:

```sh
apps/core/.venv/bin/python scripts/smoke_browser.py
```

The smoke starts a localhost synthetic inbox and uses the production dispatcher,
actor and real BrowserOS MCP. It tests inspect → select → open it → read body,
independent tabs and reconnecting the MCP session. It creates and cleans up only
its own fixture tabs. It does not use an LLM, owner accounts, microphone or TTS.

Automated cases also cover ES/EN intent, negation, ambiguity, stale refs, changed
forms/URLs/hrefs, denied/cached consent, mutation timeouts, read reconnect, missing
tabs, model claims without evidence, round exhaustion and cancellation.

One final warm fixture run measured **0.321 s to open** and **0.058 s to open the
selected reference**; an earlier endpoint-unavailable run measured 1.893 s and
0.059 s before the final href recheck. These individual adapter measurements are
not comparable before/after benchmarks or model-driven end-to-end latency.
The proposed 30% median speed improvement remains an unmeasured target.

Next gate: rerun ST-25/ST-26 with the installed gateway and voice path, then measure
at least 20 representative multi-turn Gmail/YouTube scenarios with success rate,
interventions, model/tool counts and p50/p95, separating warm and cold starts.
Only then extend postconditions/recovery and advance to durable task execution.

## 2026-09-21 evaluation update

Run `scripts/evaluate_browser.py` with the core Python environment:

- Default: 24 scripted scenarios against real BrowserOS; 24/24 passed.
- `--grounded`: observed selection prepared by the fixture, then real orchestrator
  ES/EN open/read follow-ups; 4/4 passed, zero response-model calls.
- `--llm`: two ES/EN three-turn workflows with local `qwen2.5:3b`, temporary encrypted
  memory and the real orchestrator. The final diagnostic passed **0/6 turns**; this
  is an intentionally retained negative result, not a unit-test failure hidden by
  a mock. Initial selection/ref handling and repeated tool calls exhausted budgets.

Use `--report /tmp/report.json` to retain metrics. The three modes are distinct:
scripted correctness does not establish model-driven task success. `tool_calls`
counts dispatcher invocations; internal preflight snapshots are not included in
that counter. Timings include them. Mixed-case p50/p95 include fast rejected turns
and must not be used as successful-task latency. There is no production baseline.

See [recorded results](evaluations/2026-09-21-browser.json) and the
[Jev routing assessment](research/2026-09-21-jev-routing.md). ST-25/ST-26 and
representative model-driven/voice evaluation still gate durable autonomous tasks.
