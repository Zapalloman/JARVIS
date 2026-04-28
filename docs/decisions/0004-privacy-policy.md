# ADR 0004 — Defensive-pragmatic privacy policy

- **Date:** 2026-04-28
- **Status:** Accepted (revised from initial strict-local-only stance)

## Context

User originally wanted personal data to never leave the PC. After discussion, the local 7B model may be too slow or too weak for some personal tasks (e.g., summarizing a thread of emails). User accepts cloud usage for personal data **conditional on protection**.

The honest constraint: a cloud LLM ALWAYS sees plaintext during inference. There is no end-to-end encryption that lets a remote model read content without seeing it. We can only: choose providers carefully, redact, audit, and require consent.

## Decision

Each request carries a **sensitivity tag**:
- `technical-public`: code, general web, weather, etc. → cloud freely.
- `personal-sensitive`: emails, calendar, notes, conversational memory → **local-first, cloud-conditional**.
- `biometric` (voiceprints, ID embeddings) → **never leaves the host**. No exceptions.

Personal-sensitive cloud escalation requires ALL of:
1. Provider declared zero-retention / no-training (provider config flag).
2. PII redaction before send: names, emails, phones, addresses, IDs replaced by stable placeholders. Reverse map applied to the response.
3. Per-session user consent (UI prompt: "Local model insufficient. Send redacted request to <provider>?"). Consent can be granted "for this session" or "this request only".
4. Full audit: timestamp, provider, redacted payload hash, response hash.

Local at-rest:
- Memory DB and secrets encrypted with `JARVIS_MASTER_KEY` (env var, derived to a key encryption key).
- Voiceprints stored encrypted; never logged.
- `.env` and `secrets/` in `.gitignore` enforced.

## Alternatives considered

- **Strict no-cloud for personal data.** Rejected: rules out useful capabilities the user wants (long email summarization).
- **Cloud-free with implicit redaction only.** Rejected: redaction is necessary but not sufficient. Provider retention policy matters too.

## Consequences

- The orchestrator enforces consent gates at the boundary. The user has a "strict mode" toggle (`JARVIS_STRICT_LOCAL_FOR_PERSONAL=true`) that disables all cloud escalation for personal data.
- The PII redactor is a non-trivial component (NER + rule-based). Built in Phase 1 sub-phase, hardened over time.
- Audit log is queryable: "what data went to OpenRouter last week?".
