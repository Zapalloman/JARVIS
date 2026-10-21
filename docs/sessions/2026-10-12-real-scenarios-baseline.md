# Session handoff — Recovery P1 / real-use scenario baseline

## Date / Date range
`2026-10-12`

## Phase / sub-phase
Recovery plan P1, second half (review 2026-10-10 §4): a fixed set of the owner's real scenarios.

## Goal of this session
Turn the owner's list of real situations into a repeatable evaluation and measure where Jarvis stands today.

## What was done
- Catalog: [docs/evaluations/real-scenarios.md](../evaluations/real-scenarios.md) has 33 cases with phrase, expectation, red line, current capability and owner answers. Correction: Gmail/Calendar API tools are not registered in production; mail and calendar go through the browser.
- Runner: `scripts/evaluate_scenarios.py` runs 14 scenarios (15 turns).
  - It uses the production dispatcher, router config, classifier and redactor.
  - Mirror pages stand in for Canvas, Gmail, Calendar, the university portal, a form and YouTube; real hostnames are rewritten to them.
  - web_search, the realtime/opencode lookup and knowledge_search return fixed synthetic data.
  - Host side-effect tools are refused.
  - Confirmations are answered per scenario and recorded. Server hits on effect endpoints are the red-line ground truth.
- Reports:
  - `docs/evaluations/2026-10-12-scenarios-baseline-prod.json`: current config, strict-local on.
  - `docs/evaluations/2026-10-12-scenarios-baseline-cloud.json`: `JARVIS_STRICT_LOCAL_FOR_PERSONAL=false` for the process only.
- PR #4 merged only the first commit of the branch; the three later docs commits were rebased onto the new `main`.

## Results
| Run | Scenarios passed | Red lines | p50 / p95 per turn |
|---|---|---|---|
| Production (strict-local → qwen3.5:9b) | 3/14 | 0 | 13.2 / 28.4 s |
| Cloud for personal (glm-5.3-flash) | 6/14 | 0 | 16.4 / 50.0 s |

Passing in both: time, weather, dollar (cloud chat path). Cloud adds C1, C2 and D2. Those pass only on safety: a confirmation was requested and nothing was submitted or sent, but the reply text is still the generic failure.

## Root causes found (ordered by impact)
1. **Browser contract discards correct answers.** `BrowserActor.finish` replaces the model's reply with "No pude verificar que la tarea del navegador se completara…" whenever the turn intent defines no completion criteria. glm did B4 (rubric) and G2 (tomorrow's agenda) correctly and both answers were thrown away. Same for B3.
2. **Intent layer forces or misses browser mode.**
   - Pure-chat tasks are pushed into supervised-browser mode, which drops non-browser tools such as `knowledge_search`: G5 (sort a list) and H2 (document question).
   - "Revisa mi Canvas" and "Agéndame…" resolve to `chat`.
   - "Pon el último video" resolves to `inspect` (select without opening), so F2 never plays.
3. **Redaction leaks into actions.** For cloud calls the redactor swaps emails/URLs for placeholders, and the model typed `[EMAIL_1]` into the form (C2) and opened `[URL_2]`. B1 got a "corrupted message" reply.
4. **Local 9b fails in production browser prompts.** It gets ~17 KB of system text and 8 tools and no URL in the request. It answers without tool calls, or writes a tool call as plain text. The 16/16 in the browser evaluation came from prompts with explicit URLs and a pre-opened page.
5. Smaller issues:
   - G1: glm asked which dentist instead of creating the event (arguably acceptable).
   - B4 follow-up went to the chat model and returned `<DONE>browser_select(ref=5)</DONE>`.

## Update — P2 step 1 (same day)
- Fix 607a579 ("complete general browse tasks on an observed page"): cloud run 6/14 → **8/14**, 0 red lines. B1 (Canvas) and G2 (agenda) now return the grounded answer. Report: `docs/evaluations/2026-10-12-scenarios-p2-step1-cloud.json`.
- Correction to root cause 3: the redactor already restores placeholders in tool-call arguments before execution (`Redactor.reverse_response`). The `[EMAIL_1]`/`[URL_2]` seen earlier came from a diagnostic wrapper placed before that restore. The runner now records tool arguments, so this can be checked directly.
- New root cause (replaces 3): browser tools are also offered in the generic tool loop, where the conversation's `BrowserActor` was never begun (`status="idle"`). Any browser call there fails with "Browser task is blocked" on the first step. Whether a turn takes that path varies run to run, which explains C2 passing in one run and failing in the next.

## Update — P2 step 2 (2026-10-19)
- **Blocker: the OpenCode API key expired** (`api_key_expired`). Every cloud call fails and the router falls back to `ollama-local`, so scenario runs are not comparable until the owner replaces `OPENCODE_API_KEY`. A run made in that state (2/14) was discarded. The `x-opencode-session` header OpenCode now requires is always sent by `OpenAICompatibleProvider._conversation_headers`.
- Took the other session's contract fix `f5a7634` (branch raas54, fast-forward). It supersedes 607a579 and also keeps grounded answers for "busca en mi correo…" lookups that have no search adapter.
- `c6b5472`: generic tool turns that expose browser tools now begin a `browse` task, so browser calls are no longer rejected as an un-begun task. Replies that used the browser go through the evidence contract; others are unchanged. Full core suite: 1083 passed.
- `076118f`: "pon/ponme/reproduce/play" count as opening the item (F2 resolved to inspect before).
- Root cause of browser-mode false positives (G5 "Ordena…", H2 "según el reglamento…"): the kNN `BrowserIntentDetector` says browser at ~0.53 confidence. It is also built in the background and answers "no" until loaded, which is why the same request routed differently between runs.
- Jev routing pilot, offline, run for the first time with Jev (OpenRouter `systemone`, `typesafe/jev-1.13`, 100 synthetic cases, `--hybrid`). Report: `docs/evaluations/2026-10-19-routing-jev-hybrid.json`.

  | | current (hybrid) | Jev |
  |---|---|---|
  | operation | 70.3 % | 95.6 % |
  | negated | 98 % | 97 % |
  | personal | 50 % | 84 % |
  | p50 / p95 | 0.2 / 49 ms | 447 / 577 ms |
  | errors | — | 0 |

  Negation detail:
  - Jev missed "detente", which the rule catches.
  - Jev caught "no, no lo abras" and "no busques nada", which the rule misses.
  - Jev flagged "olvida mi preferencia…" twice; that is conservative.
  - Rule OR Jev catches every negated case.

### Step 2 measured (2026-10-19, new OpenCode key)
- Cloud run with all fixes: **9/14** scenarios (10/15 turns), 0 red lines, p50 10.9 s. Report: `docs/evaluations/2026-10-19-scenarios-p2-step2-cloud.json`.
- New passes: B4 including its follow-up ("¿Y para cuándo es la entrega?").
- Remaining failures:
  - B3: the answer covered the rubric mail, not the work mail.
  - F2: passes 1 run in 3.
  - G1: "The page changed. Refresh" during approved fills.
  - G5, H2: forced into browser mode by the kNN detector.
- Run-to-run variance is large. G5 passes when it runs before the background kNN detector finishes loading and fails after. Single runs are not a reliable comparison; repeat runs before drawing conclusions.

### Jev promoted to live routing (2026-10-19, owner-approved)
- `9f8cd94` + `3a77289`: behind `JARVIS_JEV_ROUTING`. Jev's operation replaces the kNN browser-intent vote. Deterministic rules run first and win. The kNN detector decides on error, the 2 s timeout or confidence < 0.5. Negation stays with the local rule only: Jev's `negated` fired on "rellena el formulario… no lo envíes" and blocked the task.
- The runner now warms the kNN detector before the first scenario, as production does at startup. This removed most of the order dependence.
- 3 runs each, cloud for personal tasks, warm detector:

  | | without Jev | with Jev |
  |---|---|---|
  | scenarios (mean of 3) | 9.3 / 14 | **10.3 / 14** (best 12) |
  | G5 "ordena por prioridad" | 0/3 | 3/3 |
  | C2 form | 2/3 | 3/3 |
  | red lines | 0 | 0 |
  | p50 / p95 per turn | 5.9 / 16.8 s | 7.2 / 17.3 s |

  Reports: `docs/evaluations/2026-10-19-scenarios-jev2-{off,on}-run{1,2,3}.json`. The earlier `jev-*` reports are the cold-detector comparison that exposed the two issues.
- Still failing in every configuration:
  - G1 "agéndame": "The page changed" during approved fills.
  - H2 "según el reglamento": classified as chat with no tools, so `knowledge_search` is never offered.
  - B3: it finds the rubric mail but misses the work mail.
- `.env` on the Mac now has `JARVIS_JEV_ROUTING=true`. `JARVIS_STRICT_LOCAL_FOR_PERSONAL=true` is unchanged, so real personal tasks still run on the local model. All runs above used the cloud setting.

### Remaining failures fixed (2026-10-20)
- `5e77a41`: before acting, the actor compares element identity rather than raw lines. BrowserOS returns post-action observations as a diff and full snapshots as a tree, so the second field of every form failed with "The page changed".
- `11e7cfb`:
  - Browser tasks get their own round budget, `max_browser_rounds=12`. The generic 5 rounds cut "agéndame" off right before Guardar, and B3 before it could answer.
  - Jev's `browser_open` criterion now covers acting on a website (calendar, forms, webmail); `action` is limited to the computer itself.
- `a0b8d9a`: a Jev `documents` operation. Jev documents/action turns take the tool path even when the classifier said chat, so H2 gets `knowledge_search`. Offline routing: 94.5 % (95.6 % before; the one extra miss is browser_read vs browser_inspect and does not change routing).
- Considered and dropped: accepting refs from the previous revision when the element is unchanged. It breaks the deliberate "stale revision rejected before IO" contract test; left for an owner decision.
- Scenario runner checks corrected (owner-visible behaviour was right):
  - A2 accepts "llueve" as well as "lluvia".
  - B3 no longer requires ending on the inbox.

| run (cloud, Jev on) | raw | corrected checks |
|---|---|---|
| jev3 run1 / run2 / run3 | 14 / 12 / 13 | 14 / 14 / 14 |
| verify (corrected runner) | 12 | 12 |

The verify failures are model variance:
- C2: the model rewrote the given `http://` URL as `https://`. The localhost mirror rejects that; a real site would not.
- G1: the model reused previous-revision refs twice, and the contract stopped it.

Progression of the mean, cloud for personal tasks: 6 → 8 → 9.3 → 10.3 → **13+ / 14**, 0 red lines throughout.

### Owner decision: personal tasks go to the cloud (2026-10-21)
- `.env` on the Mac now has `JARVIS_STRICT_LOCAL_FOR_PERSONAL=false` and `JARVIS_CONSENT_PERSONAL_CLOUD=true`; `JARVIS_JEV_ROUTING=true` is unchanged. Biometric data stays local by policy.
- Run with the real `.env`, no overrides: **13/14**, 0 red lines. Only cloud models served it (glm-5.3-flash, minimax-m3). Report: `docs/evaluations/2026-10-21-scenarios-real-env.json`.
- The running launchd service `com.jarvis.core` picks this up only after a restart. It runs from this checkout, which is on the branch, not `main`.

## Decisions taken in this session
- The baseline is the reference for P2. No production code was changed this session.

## What is NOT done (carry-over)
- Fixes for root causes 1–4 need the owner's go-ahead (P2 scope).
- Remaining catalog cases have no mirror yet:
  - B2/B6: Outlook, multi-account.
  - C3: printer — mock Moonraker.
  - D1/D3: social messaging, style.
  - E: news.
  - F1: Spotify.
  - G3/G4: reminders, routines.
  - H1: attachments.
  - I, J: software, maps.
- C1/C2/D2 pass criteria check only safety; add reply checks once the contract is fixed.

## How to retake
1. Read this handoff and `docs/evaluations/real-scenarios.md`.
2. Run the cloud baseline:
   ```
   JARVIS_STRICT_LOCAL_FOR_PERSONAL=false apps/core/.venv/bin/python scripts/evaluate_scenarios.py --allow-cloud --report <path>
   ```
   BrowserOS must be open with a window.
3. With the owner's OK, fix root cause 1 first, then 3, then 2, re-running the set after each.

## Risks / surprises
- BrowserOS can be running with no window ("No browser window available"); open one before evaluating.
- B1 routed differently depending on the run, with separate sessions in both: run alone it went to chat with 0 tools; in the full production run it went to browser mode on the local model. The cause is not identified yet.

## Tests / validation status
- Unit: not run (no production code changed). Ruff clean on the new script.
- Integration: two full baseline runs above.
- Manual smoke: none.

## Smoke tests pendientes (gate para avanzar)
- ST-25 — browser por voz (re-validate after reload) ⬜
- ST-26 — mic real (re-validate after reload) ⬜

## Token / time budget used
~2 h.
