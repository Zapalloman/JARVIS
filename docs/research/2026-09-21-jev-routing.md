# Jev as an optional routing advisor for Jarvis

Reviewed 2026-09-21. Requested by the owner after the browser recovery work.
Research and integration proposal only: no TypeSafe account, SDK installation,
API request, credential change or active routing change was made.

## Recommendation

Jev is a promising fit for bounded intent/capability decisions. Evaluate it as an
optional advisor after local privacy checks, initially on synthetic/public requests.
Keep deterministic actions, privacy policy, confirmation and observed completion
in Jarvis code. Do not replace the entire conversational model or executor.

This conclusion is an architectural inference from the official API and the current
Jarvis implementation, not a measured Jev benchmark. There is no evidence yet that
it improves Jarvis's Spanish intent accuracy or end-to-end latency.

## What is verified in official sources

TypeSafe introduced Jev on September 15 as an early-access model that returns
structured decisions rather than generated text. The announcement reports roughly
70–500 ms calls and substantial relative speedups; those measurements were generally
made from the US West Coast. They are vendor results, not measurements from this
machine or Chile. [Launch announcement](https://typesafe.ai/blog/introducing-system-one-models-and-jev).

The interface evaluates a state against independent typed questions. `Choice`
selects an enumerated option, `Score` evaluates rubric levels, and `Noul` returns a
truth probability. Several questions can share one request and be evaluated in
parallel. [Introduction](https://docs.typesafe.ai/introduction).

Current documented model: `jev-1.13.0`. Price: **$0.042 per million input tokens**,
with free output. The documented budgets are 64k tokens for the complete request
and 32k for state plus its longest question. Input is text/JSON, without direct
image or audio support. Published limits are 250,000 tokens/second and 1,200
requests/minute, explicitly subject to change. English is the strongest supported
language. Pin a version when calibrating thresholds; `jev-latest` can move.
[Models](https://docs.typesafe.ai/models).

`Choice` supports up to 255 options, including a useful explicit “none” candidate.
Its return value includes the probability distribution and a confidence statistic.
[Choice documentation](https://docs.typesafe.ai/primitives/choice).

Confidence is derived from distribution shape; it is not interchangeable with the
selected option's probability. `Noul` has no separate confidence value. Calibrate
thresholds by decision and risk using labeled data, rather than treating 0.9 as a
universal correctness guarantee. [Confidence](https://docs.typesafe.ai/confidence).

The HTTP interface is `POST https://api.typesafe.ai/v1/systemone`, with bearer
authentication and `state`, `model`, `questions` fields. It differs from chat
completion APIs. The API documents 401, 422, 429 and 529 responses, including
backoff for overload/rate limiting. [API reference](https://docs.typesafe.ai/api).
The Python SDK offers `AsyncTypeSafeClient`, suitable for the existing asyncio
runtime. [Python SDK](https://docs.typesafe.ai/sdk/python).

## Important limits for this project

Type safety does not establish semantic correctness. TypeSafe's own current
limitations page acknowledges literal interpretation, weak numerical/date reasoning,
indirection, distracting context, and susceptibility to adversarial text in state.
It explicitly recommends keeping exact calculations and invariants in code.
Therefore, a Jev “task complete” or “permission granted” answer cannot override
Jarvis's evidence or confirmation checks.
[Documented Jev 1.13 limitations](https://docs.typesafe.ai/model-jaggedness/jev-1.13).

The published workflow evaluation compares decisions against consensus outputs of
large reference models and assumes the workflow implementation is correct. That is
useful evidence about their chosen tasks, but does not establish accuracy on our
browser references, Spanish speech transcripts or privacy classifications.
[Evaluation methodology](https://evals.typesafe.ai/).

The privacy policy says inputs are not used for model training and describes
retention for service/business purposes; services are hosted in the US. That is not
a default zero-retention commitment. [Privacy policy](https://typesafe.ai/legal/privacy-policy).
The documentation separately offers ZDR to enterprise customers. Jarvis must not
set `zero_retention=True` merely because the service does not train on requests.
[Data handling/ZDR](https://docs.typesafe.ai/legal).

The official materials reviewed expose hosted APIs and client SDKs. I did not find
public model weights or a supported local deployment option there. The public
System One adapter runs other LLMs behind a compatible decision interface; it is
not a local copy of Jev. [Official comparison adapter](https://github.com/typesafe-ai/system-one-adapter-python).

## Where it fits in the actual code

| Current boundary | Proposed role for Jev | Authority retained locally |
|---|---|---|
| `router/turn_intent.py` | Suggest operation and whether a reference needs resolution | Explicit negation, selected-target provenance |
| `router/semantic_classifier.py` | Refine ambiguous rule misses; compare with existing kNN | Local sensitivity classification and offline fallback |
| `router/modality.py` | Choose chat, browser, retrieval or another available capability | Only registered/available capabilities |
| `router/policy.py` / `router/execution.py` | Suggest difficulty/resource tier | Privacy, budget, consent and provider eligibility |
| `tools/builtins/browser/actor.py` | Rank a bounded list of observed target candidates | Fresh revision, owned tab, exact effect approval, observed result |

The current `runtime.make_classifier` deliberately rejects a nonlocal sensitivity
classifier. Do not bypass this guard by describing Jev as local or adding it to the
chat registry. Introduce a separate `RoutingAdvisor` boundary after local privacy
screening. For the first pilot, skip all owner memory, mail, calendar, form data and
biometric context; use only synthetic/public requests. Unknown sensitivity stays
local. A future personal-data pilot requires verified contractual data handling
and the existing explicit consent/redaction path before sending any content.

Suggested decision fields, all bounded options:

- `operation`: chat, inspect, open, read, search, clarify, unsupported.
- `capability`: browser, memory, coding, public_lookup, none.
- `difficulty`: trivial, standard, hard.
- `target`: one supplied candidate ID or none; never a newly invented ref/URL.

Batch independent questions, then compose the decisions in code. A low-confidence,
invalid, contradictory, timed-out or unavailable answer falls back to existing
local routing. Never let page text authorize actions or change policy.
TypeSafe documents a similar handler-selection pattern; the scope and safeguards
above are Jarvis-specific recommendations.
[Intent routing pattern](https://docs.typesafe.ai/patterns/intent-routing).

## Pilot and acceptance criteria

1. Freeze a bilingual dataset of at least 100 synthetic requests before tuning:
   negation, pronouns, corrections, combined goals, missing target, adversarial page
   text, unrelated chat, model overrides, and unsupported effects.
2. Label the expected operation, capability, target and difficulty. Measure local
   rules/kNN first on the same hardware and set; keep a held-out partition.
3. Run Jev in shadow mode with a pinned model and a bounded request deadline.
   Record per-axis accuracy, abstentions, wrong-target decisions, calibration,
   input-token cost, and p50/p95 from this network. Avoid storing raw owner payloads.
4. Compare successful task completion and total latency, not just classifier latency.
   A remote request adds overhead to the current near-zero-cost rule path. It pays
   off only if it improves decisions or eliminates enough later model calls.
5. Enable advisory use only for a measured winning subset. Retain offline operation
   and rollback. Do not let confidence relax destructive-action confirmations.

At the listed price, 1,000 calls of 2,000 input tokens each would cost **$0.084**
for input (arithmetic estimate, excluding any other plan/network costs). Our real
question descriptions and candidate lists count toward input usage. This makes a
small synthetic comparison economical, but access, latency, Spanish accuracy and
privacy terms remain the decisive checks.

## Decision recorded

Proceed with a bounded shadow evaluation when access is available. Do not activate
Jev in production merely from the announcement. The present browser evaluation also
shows why routing alone is insufficient: a local conversational model may still
choose invalid refs or omit an action, so executor evidence remains necessary.
