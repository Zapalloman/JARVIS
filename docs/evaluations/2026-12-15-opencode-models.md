# OpenCode Go models as coding workers (2026-12-15)

Same two tasks for each model through `scripts/opencode_worker.py`, graded with hidden tests the model never saw. One run per task, so small differences mean nothing.

- **Task A** (edit): tolerant restore of redaction tokens in `redact/redactor.py`. 14 hidden tests.
- **Task B** (new module): parse recurring schedules in Spanish and compute the next occurrence. 27 hidden tests.

Cost = tokens × list price. "% month" = cost ÷ that model's monthly limit on the Go plan ($10), which is what the shared allowance discounts.

| Model | A | B | Seconds A / B | USD A+B | % month A+B |
|---|---|---|---|---|---|
| deepseek-v4.1-flash | 14/14 | 27/27 | 157 / 176 | 0.019 | 0.02 |
| hy4-flash | **11/14** | 27/27 | 154 / 158 | 0.015 | 0.01 |
| glm-5.3-flash | 14/14 | 27/27 | 259 / 543 | 0.050 | 0.08 |
| qwen3.8-flash | 14/14 | 27/27 | 321 / 293 | 0.058 | 0.19 |
| hy4 | 14/14 | 27/27 | 165 / 275 | 0.141 | 0.23 |
| qwen3.7-plus | 14/14 | 27/27 | 262 / 803 | 0.155 | 0.26 |
| step-5 | 14/14 | 27/27 | 134 / 232 | 0.190 | 0.32 |
| glm-5.3 | 14/14 | 27/27 | 452 / 728 | 1.002 | 0.50 |
| minimax-m3 | 14/14 | 27/27 | 352 / 408 | 0.323 | 0.54 |
| kimi-k3.1-pro | 14/14 | 27/27 | 177 / 203 | 0.415 | 0.69 |
| glm-5.4 | not run | 27/27 | – / 549 | 0.569 | 3.79 (B only) |
| mimo-v2.6-flash | 14/14 | **no code, timeout** | 523 / 900 | 0.012 | 0.02 |

Notes:
- The estimate matches the provider's meter: monthly usage went from 15 % to 22 % during the batch, against an estimated sum of about 6.6 %.
- hy4-flash passed its own tests while breaking an explicit rule (`URL_13` restored as `URL_1` + "3"). Review is still needed when checks are green.
- deepseek-v4.1-flash hit provider overload (429) in an earlier pilot and did not finish in 7 minutes.
- glm-5.3's task A ran before the final sandbox, with a looser tool list.
- glm-5.4 did task A in a separate pilot: 305 s, about 0.19 USD, 1.2 % of the month. It was graded by its own tests and by review, not by the hidden ones.
- step-5's limit is a temporary offer, according to the provider.
- Left out: free and "contributor" models (they keep prompts or train on them), and models with data retention.
