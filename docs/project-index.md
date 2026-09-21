# Project navigation index

Base revision: `260b2fd7856dd128716acfdb9e4cd77630f2e8fe`. Generated from **416 versioned text files**.

Regenerate: `python3 scripts/index_project.py`. Only tracked working-tree files are indexed; new untracked review artifacts and symlink aliases are excluded. This is navigation metadata, not a claim of exhaustive behavioral validation. No personal memory is read or modified.

The [JSON index](project-index.json) contains SHA-256 fingerprints, document headings with line numbers, and Python symbols/imports for source and tests.

## Reading order

1. [Implemented preference memory](memory-preferences.md), [progress](../PROGRESS.md) and [latest handoff](sessions/latest.md): current behavior and validation.
2. [Baseline audit](reviews/2026-09-05-audit.md) and [recovery plan](reviews/2026-09-05-recovery-plan.md): evidence and remaining work.
3. [Architecture](architecture.md), [ADRs](decisions/README.md) and [distributed plan](plan-24-7-distributed.md): intent; reconcile against code and newer decisions.
4. [Known issues](known-issues.md) and [smoke diary](smoke-test-diary.md): historical reports.

## Documents

| Document | Lines | Title |
|---|---:|---|
| [.claude/commands/handoff.md](../.claude/commands/handoff.md) | 26 | (empty / no heading) |
| [.claude/commands/phase.md](../.claude/commands/phase.md) | 39 | Pre-flight (do this BEFORE writing any code) |
| [.claude/commands/retake.md](../.claude/commands/retake.md) | 16 | (empty / no heading) |
| [CLAUDE.md](../CLAUDE.md) | 57 | CLAUDE.md — instrucciones para Claude Code en este repo |
| [CONTRIBUTING.md](../CONTRIBUTING.md) | 86 | Contributing to Jarvis |
| [PROGRESS.md](../PROGRESS.md) | 291 | Jarvis — PROGRESS.md |
| [README.md](../README.md) | 97 | Jarvis |
| [apps/core/README.md](../apps/core/README.md) | 97 | jarvis-core |
| [apps/host-client/README.md](../apps/host-client/README.md) | 4 | jarvis-host |
| [apps/tui/README.md](../apps/tui/README.md) | 0 | (empty / no heading) |
| [docs/architecture.md](../docs/architecture.md) | 180 | Jarvis — Architecture |
| [docs/browser-tasks.md](../docs/browser-tasks.md) | 146 | Conversation-owned browser tasks |
| [docs/decisions/0001-language.md](../docs/decisions/0001-language.md) | 28 | ADR 0001 — Core in Python, clients in TypeScript |
| [docs/decisions/0002-hardware-and-local-stack.md](../docs/decisions/0002-hardware-and-local-stack.md) | 59 | ADR 0002 — Local model stack (hardware baseline) |
| [docs/decisions/0003-cloud-budget.md](../docs/decisions/0003-cloud-budget.md) | 31 | ADR 0003 — Cloud LLM provider strategy |
| [docs/decisions/0004-privacy-policy.md](../docs/decisions/0004-privacy-policy.md) | 39 | ADR 0004 — Defensive-pragmatic privacy policy |
| [docs/decisions/0005-language-i18n.md](../docs/decisions/0005-language-i18n.md) | 31 | ADR 0005 — Bilingual ES/EN with speaker recognition |
| [docs/decisions/0006-mobile-platform.md](../docs/decisions/0006-mobile-platform.md) | 29 | ADR 0006 — PWA-first for mobile |
| [docs/decisions/0007-ecosystem-topology.md](../docs/decisions/0007-ecosystem-topology.md) | 36 | ADR 0007 — Hub-and-Nodes topology |
| [docs/decisions/0008-systemd-autostart.md](../docs/decisions/0008-systemd-autostart.md) | 58 | ADR 0008 — systemd user service for autostart |
| [docs/decisions/0009-personality.md](../docs/decisions/0009-personality.md) | 48 | ADR 0009 — Persona: MCU butler + Chilean/English code-switching |
| [docs/decisions/0010-open-source-strategy.md](../docs/decisions/0010-open-source-strategy.md) | 39 | ADR 0010 — Open source MIT, data stays local |
| [docs/decisions/0011-anti-prompt-injection.md](../docs/decisions/0011-anti-prompt-injection.md) | 59 | ADR 0011 — Anti-prompt-injection as cross-cutting concern |
| [docs/decisions/README.md](../docs/decisions/README.md) | 21 | Architecture Decision Records (ADRs) |
| [docs/handoff-template.md](../docs/handoff-template.md) | 47 | Session handoff — `<phase>` / `<sub-phase>` |
| [docs/known-issues.md](../docs/known-issues.md) | 908 | Known Issues & Pre-Phase Checklist |
| [docs/memory-history.md](../docs/memory-history.md) | 146 | Semantic conversation history |
| [docs/memory-preferences.md](../docs/memory-preferences.md) | 126 | Persistent preferences — first recovery delivery |
| [docs/plan-24-7-distributed.md](../docs/plan-24-7-distributed.md) | 88 | Plan — Jarvis 24/7 distribuido (Opción B: cerebro remoto + ejecución distribuida) |
| [docs/research/2026-09-21-jev-routing.md](../docs/research/2026-09-21-jev-routing.md) | 142 | Jev as an optional routing advisor for Jarvis |
| [docs/research/browser-agent-latency.md](../docs/research/browser-agent-latency.md) | 103 | Research — How agent-browsers stay fast (latency optimization) |
| [docs/research/voice-latency.md](../docs/research/voice-latency.md) | 144 | Research — Voice pipeline latency (STT/TTS) |
| [docs/research/voice-stack-2026.md](../docs/research/voice-stack-2026.md) | 154 | Research — Mejor stack de voz local 2026 (STT + TTS + turn-taking) |
| [docs/reviews/2026-09-05-audit.md](../docs/reviews/2026-09-05-audit.md) | 367 | Project audit — actual behavior and recovery priorities |
| [docs/reviews/2026-09-05-recovery-plan.md](../docs/reviews/2026-09-05-recovery-plan.md) | 246 | Recovery plan — memory first, then dependable actions |
| [docs/roadmap.md](../docs/roadmap.md) | 920 | Jarvis — Roadmap |
| [docs/sessions/2026-04-28-phase-0-foundations.md](../docs/sessions/2026-04-28-phase-0-foundations.md) | 68 | Session handoff — Phase 0 / Foundations |
| [docs/sessions/2026-04-28-phase-1-1-python-bootstrap.md](../docs/sessions/2026-04-28-phase-1-1-python-bootstrap.md) | 76 | Session handoff — Phase 1.1 / Python project bootstrap |
| [docs/sessions/2026-04-28-phase-1.2-memory-store.md](../docs/sessions/2026-04-28-phase-1.2-memory-store.md) | 80 | Session handoff — Phase 1.2 / Memory store bootstrap |
| [docs/sessions/2026-04-28-phase-1.3-llm-providers.md](../docs/sessions/2026-04-28-phase-1.3-llm-providers.md) | 90 | Session handoff — Phase 1.3 / LLM provider abstraction + first adapters |
| [docs/sessions/2026-04-29-phase-1.4-router.md](../docs/sessions/2026-04-29-phase-1.4-router.md) | 98 | Session handoff — Phase 1.4 / Classifier + router |
| [docs/sessions/2026-05-03-phase-1.4.1-async-bridge.md](../docs/sessions/2026-05-03-phase-1.4.1-async-bridge.md) | 115 | Session handoff — Phase 1.4.1 / Conversational-bridge async dispatch |
| [docs/sessions/2026-05-03-phase-1.5-tool-dispatcher.md](../docs/sessions/2026-05-03-phase-1.5-tool-dispatcher.md) | 109 | Session handoff — Phase 1.5 / Tool dispatcher skeleton |
| [docs/sessions/2026-05-07-phase-1.4.2-pii-redactor.md](../docs/sessions/2026-05-07-phase-1.4.2-pii-redactor.md) | 101 | Handoff — Phase 1.4.2: PII Redactor |
| [docs/sessions/2026-05-07-phase-1.6-cli-loop.md](../docs/sessions/2026-05-07-phase-1.6-cli-loop.md) | 90 | Session handoff — Phase 1.6 / CLI loop end-to-end |
| [docs/sessions/2026-05-07-phase-1.7-tui.md](../docs/sessions/2026-05-07-phase-1.7-tui.md) | 100 | Session handoff — Phase 1.7 / TUI shell |
| [docs/sessions/2026-05-07-phase-2.1-stt.md](../docs/sessions/2026-05-07-phase-2.1-stt.md) | 67 | Session handoff — Phase 2.1 / STT integration |
| [docs/sessions/2026-05-07-phase-2.2-tts.md](../docs/sessions/2026-05-07-phase-2.2-tts.md) | 108 | Session handoff — Phase 2.2 / TTS integration |
| [docs/sessions/2026-05-07-phase-2.3-wakeword.md](../docs/sessions/2026-05-07-phase-2.3-wakeword.md) | 96 | Session handoff — Phase 2.3 / Wake word detection |
| [docs/sessions/2026-05-07-phase-2.4-speaker.md](../docs/sessions/2026-05-07-phase-2.4-speaker.md) | 111 | Session handoff — Phase 2.4 / Speaker verification |
| [docs/sessions/2026-05-08-phase-2-5-voice-loop.md](../docs/sessions/2026-05-08-phase-2-5-voice-loop.md) | 135 | Session handoff — Phase 2.5 / Voice loop on host |
| [docs/sessions/2026-05-08-phase-2-6a-ambient-core.md](../docs/sessions/2026-05-08-phase-2-6a-ambient-core.md) | 80 | Session handoff — Phase 2.6a / Ambient session core |
| [docs/sessions/2026-05-10-phase-2.6b-ambient-host-client.md](../docs/sessions/2026-05-10-phase-2.6b-ambient-host-client.md) | 116 | Session handoff — Phase 2.6b / Ambient host-client |
| [docs/sessions/2026-05-10-phase-2.6c-ambient-wiring.md](../docs/sessions/2026-05-10-phase-2.6c-ambient-wiring.md) | 118 | Session handoff — Phase 2.6c / Ambient main.py wiring + TUI verification |
| [docs/sessions/2026-05-10-phase-3a-os-tools.md](../docs/sessions/2026-05-10-phase-3a-os-tools.md) | 76 | Session handoff — Phase 3a — OS-control tools |
| [docs/sessions/2026-05-10-phase-3b1-web-tools.md](../docs/sessions/2026-05-10-phase-3b1-web-tools.md) | 89 | Session handoff — Phase 3b.1 — Web fetch + search tools |
| [docs/sessions/2026-05-10-phase-3e-knowledge-ingest.md](../docs/sessions/2026-05-10-phase-3e-knowledge-ingest.md) | 73 | Session handoff — Phase 3b.2 + ST-13 — Playwright browser automation |
| [docs/sessions/2026-05-12-ki02-voice-tui.md](../docs/sessions/2026-05-12-ki02-voice-tui.md) | 122 | Session Handoff — 2026-05-12 — KI-02 Voice→TUI + Phase 3c Code Sandbox |
| [docs/sessions/2026-05-12-phase-3b2-playwright.md](../docs/sessions/2026-05-12-phase-3b2-playwright.md) | 73 | Session handoff — Phase 3b.2 + ST-13 — Playwright browser automation |
| [docs/sessions/2026-05-12-phase-3b3-speed-openrouter.md](../docs/sessions/2026-05-12-phase-3b3-speed-openrouter.md) | 73 | Handoff — Phase 3b.3: Speed & Cloud Routing |
| [docs/sessions/2026-05-12-phase-3b4-streaming-tui.md](../docs/sessions/2026-05-12-phase-3b4-streaming-tui.md) | 92 | Handoff — Phase 3b.4: Streaming + TUI fix |
| [docs/sessions/2026-05-12-phase-override-coding-agent.md](../docs/sessions/2026-05-12-phase-override-coding-agent.md) | 122 | Session Handoff — 2026-05-12 — KI-02 Voice→TUI + Phase 3c Code Sandbox |
| [docs/sessions/2026-05-12-phase-tui-polish.md](../docs/sessions/2026-05-12-phase-tui-polish.md) | 83 | Handoff — TUI polish: MetaBar, token tracking, voice status |
| [docs/sessions/2026-05-13-voice-debug-setup.md](../docs/sessions/2026-05-13-voice-debug-setup.md) | 140 | Session handoff — Phase 2 (voice) / Watcher fix + continuous voice mode |
| [docs/sessions/2026-05-14-groq-stt-ptt-fix.md](../docs/sessions/2026-05-14-groq-stt-ptt-fix.md) | 124 | Session handoff — Phase 2 (voice) / Groq STT + PTT Queue fix |
| [docs/sessions/2026-05-14-voice-ptt-debug.md](../docs/sessions/2026-05-14-voice-ptt-debug.md) | 165 | Session handoff — Phase 2 (voice) / PTT debug |
| [docs/sessions/2026-05-14-voice-watcher-fix.md](../docs/sessions/2026-05-14-voice-watcher-fix.md) | 140 | Session handoff — Phase 2 (voice) / Watcher fix + continuous voice mode |
| [docs/sessions/2026-05-18-phase-2-7-tool-aware-streaming.md](../docs/sessions/2026-05-18-phase-2-7-tool-aware-streaming.md) | 102 | Session handoff — Phase 2.7: tool-aware streaming |
| [docs/sessions/2026-05-18-phase-3c-tools-tui.md](../docs/sessions/2026-05-18-phase-3c-tools-tui.md) | 109 | Session handoff — Phase 3c: full tool suite in TUI + smoke test gate |
| [docs/sessions/2026-05-18-voice-polish.md](../docs/sessions/2026-05-18-voice-polish.md) | 109 | Session handoff — Phase 3c: full tool suite in TUI + smoke test gate |
| [docs/sessions/2026-05-19-st16-tool-quality.md](../docs/sessions/2026-05-19-st16-tool-quality.md) | 245 | Session handoff — Smoke gate ST-16 (tool quality + persona tightening) |
| [docs/sessions/2026-05-19-tool-calling-fixes.md](../docs/sessions/2026-05-19-tool-calling-fixes.md) | 189 | Session handoff — ST-15 verified + ST-16 partial (tool-calling stability fixes) |
| [docs/sessions/2026-05-20-kimi-bridge-architecture.md](../docs/sessions/2026-05-20-kimi-bridge-architecture.md) | 224 | Session handoff — Phase 3f: Tool routing to Kimi K2.6 |
| [docs/sessions/2026-05-23-phase-3f-tool-routing.md](../docs/sessions/2026-05-23-phase-3f-tool-routing.md) | 212 | Session handoff — Phase 3f: Tool routing to Kimi K2.6 |
| [docs/sessions/2026-05-23-realtime-opencode-delegation.md](../docs/sessions/2026-05-23-realtime-opencode-delegation.md) | 134 | Session handoff — Phase 3f: realtime via opencode delegation ✅ |
| [docs/sessions/2026-05-23b-tui-polish-and-hud.md](../docs/sessions/2026-05-23b-tui-polish-and-hud.md) | 122 | Session handoff — Phase 1.7b: TUI polish + HUD panel + persona name-tolerance |
| [docs/sessions/2026-05-24-neural-orb-and-stt-groq.md](../docs/sessions/2026-05-24-neural-orb-and-stt-groq.md) | 103 | Session handoff — Neural orb (AI presence) + STT root-cause fix (Groq) |
| [docs/sessions/2026-05-24-phase-3d1-oauth-calendar.md](../docs/sessions/2026-05-24-phase-3d1-oauth-calendar.md) | 81 | Session handoff — Phase 3d.1: OAuth foundation + Google Calendar |
| [docs/sessions/2026-05-26-gmail-send-debug.md](../docs/sessions/2026-05-26-gmail-send-debug.md) | 112 | Session handoff — Phase 3d.2 Gmail + envío end-to-end (debug) |
| [docs/sessions/2026-05-26-phase-3d2-gmail.md](../docs/sessions/2026-05-26-phase-3d2-gmail.md) | 84 | Session handoff — Phase 3d.2: Gmail |
| [docs/sessions/2026-05-26-phase-3d3-drive.md](../docs/sessions/2026-05-26-phase-3d3-drive.md) | 98 | Session handoff — Phase 3d.3 Drive + cierre de 3d (Google integrations) |
| [docs/sessions/2026-05-29-phase-3g1-modality.md](../docs/sessions/2026-05-29-phase-3g1-modality.md) | 104 | Session handoff — Phase 3g.2 (supervised browser actor) |
| [docs/sessions/2026-05-31-push-lint-cleanup.md](../docs/sessions/2026-05-31-push-lint-cleanup.md) | 53 | Session handoff — Push reconciliation + lint cleanup |
| [docs/sessions/2026-06-02-phase-3g2-supervised-browser.md](../docs/sessions/2026-06-02-phase-3g2-supervised-browser.md) | 104 | Session handoff — Phase 3g.2 (supervised browser actor) |
| [docs/sessions/2026-06-07-browser-solido-ki25-ki27.md](../docs/sessions/2026-06-07-browser-solido-ki25-ki27.md) | 118 | Session handoff — "Browser sólido": KI-25 (velocidad) + KI-27 (modalidad pegajosa) |
| [docs/sessions/2026-06-07-phase-3g3-cdp-and-browser-routing.md](../docs/sessions/2026-06-07-phase-3g3-cdp-and-browser-routing.md) | 95 | Session handoff — Phase 3g.3 (CDP attach) + KI-26 (browser modality routing) |
| [docs/sessions/2026-06-08-browseros-mcp-migration.md](../docs/sessions/2026-06-08-browseros-mcp-migration.md) | 105 | Session handoff — Migración del backend de navegador a BrowserOS-MCP (Paso 3) |
| [docs/sessions/2026-06-17-ki25-snapshot-prune.md](../docs/sessions/2026-06-17-ki25-snapshot-prune.md) | 80 | Session handoff — Browser sólido / KI-25 (poda de snapshots) + descubrimiento KI-28 |
| [docs/sessions/2026-06-17-opencode-go-and-router-v2-plan.md](../docs/sessions/2026-06-17-opencode-go-and-router-v2-plan.md) | 67 | Session handoff — LLM → OpenCode Go + plan Router v2 (absorbe KI-28) |
| [docs/sessions/2026-06-18-router-v2-browser-intent.md](../docs/sessions/2026-06-18-router-v2-browser-intent.md) | 79 | Session handoff — Router v2 sub-fase (a): detector semántico de intención-browser |
| [docs/sessions/2026-06-27-ki31-ki32-fixes.md](../docs/sessions/2026-06-27-ki31-ki32-fixes.md) | 188 | Session handoff — KI-31 (warm-up del detector) + KI-32 (cuelgue tras Gmail) |
| [docs/sessions/2026-06-28-voice-quickwins-browser-dialect.md](../docs/sessions/2026-06-28-voice-quickwins-browser-dialect.md) | 100 | Session handoff — KI-35 + KI-34 (voz) + KI-32 (3er flip de BrowserOS) + KI-36 (eco) |
| [docs/sessions/2026-06-30-voice-stack-kokoro-stt.md](../docs/sessions/2026-06-30-voice-stack-kokoro-stt.md) | 134 | Session handoff — Voz Fase A: investigación profunda + STT fix + Kokoro TTS local |
| [docs/sessions/2026-07-01-voice-phase-c-silero-vad.md](../docs/sessions/2026-07-01-voice-phase-c-silero-vad.md) | 107 | Session handoff — Voz Fase C paso 1: Silero VAD (endpointing por probabilidad de habla) |
| [docs/sessions/2026-07-01-voice-phase-c-smart-turn.md](../docs/sessions/2026-07-01-voice-phase-c-smart-turn.md) | 146 | Session handoff — Voz Fase C paso 2: Smart Turn v3 (fin-de-turno semántico) |
| [docs/sessions/2026-07-02-voice-fase-c-silero-smartturn.md](../docs/sessions/2026-07-02-voice-fase-c-silero-smartturn.md) | 102 | Session handoff — Voz Fase C completa (Silero VAD + Smart Turn) + 3 crashes cazados live |
| [docs/sessions/2026-07-02-voice-phase-b-parakeet-stt.md](../docs/sessions/2026-07-02-voice-phase-b-parakeet-stt.md) | 159 | Session handoff — Voz Fase B: Parakeet-TDT STT local (sherpa-onnx) + lever #0 e2e |
| [docs/sessions/2026-07-03-ki39-audio-devices-ki30.md](../docs/sessions/2026-07-03-ki39-audio-devices-ki30.md) | 101 | Session handoff — Reconciliación + Parakeet live + KI-39 resuelto + KI-30 fast-path (validado por Javier) |
| [docs/sessions/2026-07-03-phase-4.1-server-mode-pairing.md](../docs/sessions/2026-07-03-phase-4.1-server-mode-pairing.md) | 145 | Session handoff — Phase 4.1: Server mode + pairing + tunnel (docs) |
| [docs/sessions/2026-07-03-phase-4.2-slice1-pwa-chat.md](../docs/sessions/2026-07-03-phase-4.2-slice1-pwa-chat.md) | 127 | Session handoff — Phase 4.2 slice 1: PWA chat de texto (+ ST-21 + systemd) |
| [docs/sessions/2026-07-03-reconciliacion-parakeet.md](../docs/sessions/2026-07-03-reconciliacion-parakeet.md) | 101 | Session handoff — Reconciliación + Parakeet live + KI-39 resuelto + KI-30 fast-path (validado por Javier) |
| [docs/sessions/2026-07-03-voice-fase-d-prefetch-smartturn-guard.md](../docs/sessions/2026-07-03-voice-fase-d-prefetch-smartturn-guard.md) | 159 | Session handoff — Voice Fase D #1 (prefetch) + Smart Turn guard (Fase C.2 validada live) |
| [docs/sessions/2026-07-04-phase-4.2-slice2-voice.md](../docs/sessions/2026-07-04-phase-4.2-slice2-voice.md) | 149 | Session handoff — Phase 4.2 slice 2: voz en la PWA (PTT + TTS) |
| [docs/sessions/2026-07-04-phase-4.2-slice3-pwa-shell.md](../docs/sessions/2026-07-04-phase-4.2-slice3-pwa-shell.md) | 100 | Session handoff — Phase 4.2 slice 3: PWA shell (manifest + SW + icon) |
| [docs/sessions/2026-07-05-phase-4.2.1-voice-polish.md](../docs/sessions/2026-07-05-phase-4.2.1-voice-polish.md) | 174 | Session handoff — Phase 4.2.1 + 4.2.2: PWA voice polish + language pin |
| [docs/sessions/2026-07-06-phase-3a-os-tools-smoke.md](../docs/sessions/2026-07-06-phase-3a-os-tools-smoke.md) | 116 | Session handoff — Phase 3a follow-up: OS tools alcance + smoke live |
| [docs/sessions/2026-07-06-phase-4.2.3-screenshot-followups.md](../docs/sessions/2026-07-06-phase-4.2.3-screenshot-followups.md) | 107 | Session handoff — 4.2.3 screenshot follow-ups (settle, on-demand tool, lightbox) |
| [docs/sessions/2026-07-06-phase-4.2.3-screenshots-backlog.md](../docs/sessions/2026-07-06-phase-4.2.3-screenshots-backlog.md) | 102 | Session handoff — 4.2.3 screenshots browser→PWA + 4.2.4 icono mic + backlog chico |
| [docs/sessions/2026-07-07-phase-4.2.3a-workspace-keyring.md](../docs/sessions/2026-07-07-phase-4.2.3a-workspace-keyring.md) | 91 | Session handoff — 4.2.3a (dedicated workspace) + keyring + thumbnail |
| [docs/sessions/2026-07-09-ki43-browseros-display-env.md](../docs/sessions/2026-07-09-ki43-browseros-display-env.md) | 109 | Session handoff — KI-43 (BrowserOS no arranca desde systemd: sin display) |
| [docs/sessions/2026-07-12-ki44-ki45-browser-resilience.md](../docs/sessions/2026-07-12-ki44-ki45-browser-resilience.md) | 121 | Session handoff — KI-44 (windowrule ws10 no disparaba) + KI-45 (sesión MCP zombie) |
| [docs/sessions/2026-08-11-closeout-ki42-tool-loop-instrumentation.md](../docs/sessions/2026-08-11-closeout-ki42-tool-loop-instrumentation.md) | 95 | Session handoff — Close-out del carril KI-42/44/45: instrumentación del tool-loop |
| [docs/sessions/2026-08-11-mac-as-hub.md](../docs/sessions/2026-08-11-mac-as-hub.md) | 128 | Session handoff — Fase 6.5 / Mac M4 Pro como hub principal |
| [docs/sessions/2026-08-11-portability-mac-os.md](../docs/sessions/2026-08-11-portability-mac-os.md) | 136 | Session handoff — Fase 6.5 / Portabilidad a macOS |
| [docs/sessions/2026-08-22-browseros-st25-mac.md](../docs/sessions/2026-08-22-browseros-st25-mac.md) | 131 | Session handoff — ST-25 BrowserOS en Mac (instalación + MCP dialect + Ollama tool-calling) |
| [docs/sessions/2026-08-22-io-mac.md](../docs/sessions/2026-08-22-io-mac.md) | 74 | Session handoff — Fase 6.5 / I/O macOS (app_launch + ambient BlackHole) |
| [docs/sessions/2026-08-22-voice-local.md](../docs/sessions/2026-08-22-voice-local.md) | 85 | Session handoff — Fase 6.5 / Voz local en Mac (Parakeet + Kokoro + VAD + turn) |
| [docs/sessions/2026-08-28-model-rebenchmark.md](../docs/sessions/2026-08-28-model-rebenchmark.md) | 61 | Session handoff — Re-benchmark tool-loop models + swap to qwen3.8-flash |
| [docs/sessions/2026-08-28-router-refinements.md](../docs/sessions/2026-08-28-router-refinements.md) | 58 | Session handoff — Router v2 refinements: seed 213 + browser follow-ups + coding-agent tier |
| [docs/sessions/2026-08-28-router-v2.md](../docs/sessions/2026-08-28-router-v2.md) | 81 | Session handoff — Router v2: hybrid classifier + execution tiers (Phase 5.0) |
| [docs/sessions/2026-09-05-project-audit.md](../docs/sessions/2026-09-05-project-audit.md) | 94 | Session handoff — documentation index and current-code audit |
| [docs/sessions/2026-09-14-preferences-and-execution.md](../docs/sessions/2026-09-14-preferences-and-execution.md) | 110 | Session handoff — persistent preferences and execution boundary |
| [docs/sessions/2026-09-14-semantic-history.md](../docs/sessions/2026-09-14-semantic-history.md) | 98 | Session handoff — semantic conversation history |
| [docs/sessions/2026-09-15-browser-task-contract.md](../docs/sessions/2026-09-15-browser-task-contract.md) | 103 | Session handoff — conversation-owned browser task contract |
| [docs/sessions/2026-09-21-browser-evaluation-and-jev.md](../docs/sessions/2026-09-21-browser-evaluation-and-jev.md) | 103 | Session handoff — browser evidence, repeatable evaluation and Jev research |
| [docs/setup/google-integration.md](../docs/setup/google-integration.md) | 101 | Google integration (Calendar / Gmail / Drive) |
| [docs/setup/tailscale.md](../docs/setup/tailscale.md) | 98 | Tailscale — acceso remoto al Hub (Phase 4.1) |
| [docs/smoke-test-diary.md](../docs/smoke-test-diary.md) | 865 | Jarvis — Smoke Test Diary |

## Source modules and entry points

| File | Lines | Purpose / top-level symbols |
|---|---:|---|
| [apps/core/scripts/bench_tool_models.py](../apps/core/scripts/bench_tool_models.py) | 316 | Benchmark tool-calling models for browser action turns (KI-25). |
| [apps/core/scripts/eval_browseros_mcp.py](../apps/core/scripts/eval_browseros_mcp.py) | 264 | Evaluate BrowserOS-MCP as a structured-snapshot browser backend (Paso 3). |
| [apps/core/scripts/sweep_go_models.py](../apps/core/scripts/sweep_go_models.py) | 121 | Sweep every model on the OpenCode Go flat plan with a 1-round tool-call probe. |
| [apps/core/src/jarvis_core/__init__.py](../apps/core/src/jarvis_core/__init__.py) | 3 | Jarvis orchestrator core. |
| [apps/core/src/jarvis_core/ambient/__init__.py](../apps/core/src/jarvis_core/ambient/__init__.py) | 13 | Ambient / meeting mode — rolling transcript, trigger detection, privacy policy. |
| [apps/core/src/jarvis_core/ambient/policy_hook.py](../apps/core/src/jarvis_core/ambient/policy_hook.py) | 36 | Ambient routing policy hook. |
| [apps/core/src/jarvis_core/ambient/session.py](../apps/core/src/jarvis_core/ambient/session.py) | 185 | AmbientSession — rolling transcript window with token budget. |
| [apps/core/src/jarvis_core/ambient/triggers.py](../apps/core/src/jarvis_core/ambient/triggers.py) | 88 | Ambient trigger detection — name mention, hotkey, explicit API call. |
| [apps/core/src/jarvis_core/app.py](../apps/core/src/jarvis_core/app.py) | 80 | FastAPI application factory (server mode — the Hub gateway, Phase 4.1). |
| [apps/core/src/jarvis_core/cli.py](../apps/core/src/jarvis_core/cli.py) | 506 | `jarvis "<text>"` — end-to-end CLI for one-shot turns. |
| [apps/core/src/jarvis_core/config.py](../apps/core/src/jarvis_core/config.py) | 361 | Runtime configuration loaded from environment / .env at repo root. |
| [apps/core/src/jarvis_core/consent.py](../apps/core/src/jarvis_core/consent.py) | 67 | Persisted user consent for routing personal-sensitive data to the cloud. |
| [apps/core/src/jarvis_core/gateway/__init__.py](../apps/core/src/jarvis_core/gateway/__init__.py) | 7 | Multi-device gateway (Phase 4.1): pairing, device auth, remote chat. |
| [apps/core/src/jarvis_core/gateway/api.py](../apps/core/src/jarvis_core/gateway/api.py) | 337 | Gateway HTTP/WS endpoints: POST /v1/pair and WS /v1/chat (Phase 4.1). |
| [apps/core/src/jarvis_core/gateway/auth.py](../apps/core/src/jarvis_core/gateway/auth.py) | 47 | Bearer-token auth for gateway endpoints (HTTP and WebSocket). |
| [apps/core/src/jarvis_core/gateway/confirm.py](../apps/core/src/jarvis_core/gateway/confirm.py) | 57 | Per-connection tool confirmation for server mode (human-in-the-loop). |
| [apps/core/src/jarvis_core/gateway/devices.py](../apps/core/src/jarvis_core/gateway/devices.py) | 178 | Device registry and pairing codes (Phase 4.1, ADR 0007). |
| [apps/core/src/jarvis_core/gateway/media.py](../apps/core/src/jarvis_core/gateway/media.py) | 61 | Ephemeral media served to paired devices (Phase 4.2.3). |
| [apps/core/src/jarvis_core/gateway/runtime.py](../apps/core/src/jarvis_core/gateway/runtime.py) | 105 | Server-mode wiring: build the orchestrator stack inside the FastAPI app. |
| [apps/core/src/jarvis_core/health.py](../apps/core/src/jarvis_core/health.py) | 20 | Health endpoint. |
| [apps/core/src/jarvis_core/ingest/__init__.py](../apps/core/src/jarvis_core/ingest/__init__.py) | 7 | Document ingest pipeline for Phase 3e personal knowledge. |
| [apps/core/src/jarvis_core/ingest/chunker.py](../apps/core/src/jarvis_core/ingest/chunker.py) | 59 | Sliding-window text chunker. |
| [apps/core/src/jarvis_core/ingest/loader.py](../apps/core/src/jarvis_core/ingest/loader.py) | 61 | File loaders for the ingest pipeline. |
| [apps/core/src/jarvis_core/ingest/pipeline.py](../apps/core/src/jarvis_core/ingest/pipeline.py) | 98 | IngestPipeline — orchestrates file loading, chunking, and storing. |
| [apps/core/src/jarvis_core/integrations/__init__.py](../apps/core/src/jarvis_core/integrations/__init__.py) | 0 |  |
| [apps/core/src/jarvis_core/integrations/google/__init__.py](../apps/core/src/jarvis_core/integrations/google/__init__.py) | 1 | Google integrations (Calendar/Gmail/Drive) — native APIs with local OAuth. |
| [apps/core/src/jarvis_core/integrations/google/auth.py](../apps/core/src/jarvis_core/integrations/google/auth.py) | 167 | Google OAuth2 (installed-app) helper. |
| [apps/core/src/jarvis_core/integrations/google/calendar.py](../apps/core/src/jarvis_core/integrations/google/calendar.py) | 105 | Google Calendar client — thin wrapper over the Calendar v3 service. |
| [apps/core/src/jarvis_core/integrations/google/drive.py](../apps/core/src/jarvis_core/integrations/google/drive.py) | 167 | Google Drive client — thin wrapper over the Drive v3 service. |
| [apps/core/src/jarvis_core/integrations/google/gmail.py](../apps/core/src/jarvis_core/integrations/google/gmail.py) | 157 | Google Gmail client — thin wrapper over the Gmail v1 service. |
| [apps/core/src/jarvis_core/llm/__init__.py](../apps/core/src/jarvis_core/llm/__init__.py) | 38 | LLM provider abstraction. |
| [apps/core/src/jarvis_core/llm/base.py](../apps/core/src/jarvis_core/llm/base.py) | 165 | LLM provider contract. |
| [apps/core/src/jarvis_core/llm/ollama_provider.py](../apps/core/src/jarvis_core/llm/ollama_provider.py) | 180 | Local Ollama adapter. |
| [apps/core/src/jarvis_core/llm/openai_compatible_provider.py](../apps/core/src/jarvis_core/llm/openai_compatible_provider.py) | 249 | OpenAI-compatible adapter. |
| [apps/core/src/jarvis_core/llm/registry.py](../apps/core/src/jarvis_core/llm/registry.py) | 148 | Provider registry. |
| [apps/core/src/jarvis_core/llm/smoke.py](../apps/core/src/jarvis_core/llm/smoke.py) | 100 | End-to-end smoke test: load registry, send one prompt, print the reply. |
| [apps/core/src/jarvis_core/main.py](../apps/core/src/jarvis_core/main.py) | 22 | Entrypoint for `jarvis-core` command. |
| [apps/core/src/jarvis_core/memory/__init__.py](../apps/core/src/jarvis_core/memory/__init__.py) | 35 | Persistent memory: structured (SQLite) + vector (LanceDB) + at-rest crypto. |
| [apps/core/src/jarvis_core/memory/conversation.py](../apps/core/src/jarvis_core/memory/conversation.py) | 243 | Owner-only preference commands, isolated from general tools and web content. |
| [apps/core/src/jarvis_core/memory/crypto.py](../apps/core/src/jarvis_core/memory/crypto.py) | 66 | Field-level encryption for sensitive memory at rest. |
| [apps/core/src/jarvis_core/memory/db.py](../apps/core/src/jarvis_core/memory/db.py) | 67 | Async SQLAlchemy engine + session factory + bootstrap. |
| [apps/core/src/jarvis_core/memory/embedder.py](../apps/core/src/jarvis_core/memory/embedder.py) | 91 | Pluggable embedder implementations for knowledge/ingest store. |
| [apps/core/src/jarvis_core/memory/episodic.py](../apps/core/src/jarvis_core/memory/episodic.py) | 560 | Local, versioned episodic index. Encrypted SQL is the source of truth. |
| [apps/core/src/jarvis_core/memory/knowledge.py](../apps/core/src/jarvis_core/memory/knowledge.py) | 151 | KnowledgeStore — LanceDB table for ingested document chunks. |
| [apps/core/src/jarvis_core/memory/manager.py](../apps/core/src/jarvis_core/memory/manager.py) | 278 | High-level facade over structured + vector memory. |
| [apps/core/src/jarvis_core/memory/models.py](../apps/core/src/jarvis_core/memory/models.py) | 191 | SQLAlchemy 2.0 declarative models for the structured memory store. |
| [apps/core/src/jarvis_core/memory/preferences.py](../apps/core/src/jarvis_core/memory/preferences.py) | 154 | Explicit, encrypted owner preferences over the existing Fact store. |
| [apps/core/src/jarvis_core/memory/vector.py](../apps/core/src/jarvis_core/memory/vector.py) | 168 | Vector store wrapper around LanceDB + a pluggable embedder. |
| [apps/core/src/jarvis_core/orchestrator.py](../apps/core/src/jarvis_core/orchestrator.py) | 1883 | End-to-end pipeline: text in → persona+context → router → memory → text out. |
| [apps/core/src/jarvis_core/persona.py](../apps/core/src/jarvis_core/persona.py) | 375 | Persona prompt assembler — basic version of ADR 0009. |
| [apps/core/src/jarvis_core/redact/__init__.py](../apps/core/src/jarvis_core/redact/__init__.py) | 6 | PII redactor for cloud-bound personal-sensitive content. |
| [apps/core/src/jarvis_core/redact/detector.py](../apps/core/src/jarvis_core/redact/detector.py) | 172 | PII detector: regex patterns + optional spaCy NER. |
| [apps/core/src/jarvis_core/redact/redactor.py](../apps/core/src/jarvis_core/redact/redactor.py) | 173 | Redactor: replace PII with stable placeholders and reverse after LLM response. |
| [apps/core/src/jarvis_core/router/__init__.py](../apps/core/src/jarvis_core/router/__init__.py) | 75 | Request router. |
| [apps/core/src/jarvis_core/router/bridge.py](../apps/core/src/jarvis_core/router/bridge.py) | 223 | Conversational-bridge primitives (Phase 1.4.1). |
| [apps/core/src/jarvis_core/router/browser_intent.py](../apps/core/src/jarvis_core/router/browser_intent.py) | 152 | Semantic browser-intent detector (Router v2, Phase 5.0 sub-phase a). |
| [apps/core/src/jarvis_core/router/classifier.py](../apps/core/src/jarvis_core/router/classifier.py) | 567 | Two-axis request classifier (difficulty x sensitivity). |
| [apps/core/src/jarvis_core/router/execution.py](../apps/core/src/jarvis_core/router/execution.py) | 228 | Policy enforcement at the actual LLM boundary, including every tool round. |
| [apps/core/src/jarvis_core/router/loader.py](../apps/core/src/jarvis_core/router/loader.py) | 149 | YAML loader for `router.yaml`. |
| [apps/core/src/jarvis_core/router/modality.py](../apps/core/src/jarvis_core/router/modality.py) | 218 | Execution-modality selector (Phase 3g). |
| [apps/core/src/jarvis_core/router/override.py](../apps/core/src/jarvis_core/router/override.py) | 183 | Routing override — extract explicit model/backend directives from user text. |
| [apps/core/src/jarvis_core/router/policy.py](../apps/core/src/jarvis_core/router/policy.py) | 243 | Routing policy. |
| [apps/core/src/jarvis_core/router/router.py](../apps/core/src/jarvis_core/router/router.py) | 529 | Router orchestration: classify → decide → call (with fallback chain). |
| [apps/core/src/jarvis_core/router/semantic_classifier.py](../apps/core/src/jarvis_core/router/semantic_classifier.py) | 323 | Hybrid request classifier (Router v2, Phase 5.0 sub-phase b). |
| [apps/core/src/jarvis_core/router/smoke.py](../apps/core/src/jarvis_core/router/smoke.py) | 218 | End-to-end smoke for the router. |
| [apps/core/src/jarvis_core/router/turn_intent.py](../apps/core/src/jarvis_core/router/turn_intent.py) | 137 | Owner turn contract for browser routing; references require observed context. |
| [apps/core/src/jarvis_core/runtime.py](../apps/core/src/jarvis_core/runtime.py) | 79 | Shared memory and classifier construction for embedded clients and gateway. |
| [apps/core/src/jarvis_core/speaker/__init__.py](../apps/core/src/jarvis_core/speaker/__init__.py) | 6 | Speaker verification package. |
| [apps/core/src/jarvis_core/speaker/base.py](../apps/core/src/jarvis_core/speaker/base.py) | 63 | Speaker verifier interface. |
| [apps/core/src/jarvis_core/speaker/speechbrain.py](../apps/core/src/jarvis_core/speaker/speechbrain.py) | 141 | SpeechBrain ECAPA-TDNN speaker verifier. |
| [apps/core/src/jarvis_core/speaker/store.py](../apps/core/src/jarvis_core/speaker/store.py) | 64 | Encrypted voiceprint storage. |
| [apps/core/src/jarvis_core/stt/__init__.py](../apps/core/src/jarvis_core/stt/__init__.py) | 16 | STT (speech-to-text) package. |
| [apps/core/src/jarvis_core/stt/api.py](../apps/core/src/jarvis_core/stt/api.py) | 122 | FastAPI routes for STT: batch POST + WebSocket streaming. |
| [apps/core/src/jarvis_core/stt/audio.py](../apps/core/src/jarvis_core/stt/audio.py) | 82 | Audio ingestion helpers: normalize browser recordings to WAV. |
| [apps/core/src/jarvis_core/stt/base.py](../apps/core/src/jarvis_core/stt/base.py) | 54 | STT engine interface and result models. |
| [apps/core/src/jarvis_core/stt/factory.py](../apps/core/src/jarvis_core/stt/factory.py) | 49 | Config-driven STT engine selection. |
| [apps/core/src/jarvis_core/stt/groq_engine.py](../apps/core/src/jarvis_core/stt/groq_engine.py) | 191 | Groq Whisper STT engine — fast cloud transcription via Groq's LPU API. |
| [apps/core/src/jarvis_core/stt/language.py](../apps/core/src/jarvis_core/stt/language.py) | 54 | Lightweight ES/EN language guess for transcripts (Phase 4.2.1). |
| [apps/core/src/jarvis_core/stt/parakeet.py](../apps/core/src/jarvis_core/stt/parakeet.py) | 214 | Parakeet-TDT STT engine — local, offline transcription via sherpa-onnx. |
| [apps/core/src/jarvis_core/stt/whisper.py](../apps/core/src/jarvis_core/stt/whisper.py) | 109 | faster-whisper STT engine implementation. |
| [apps/core/src/jarvis_core/tools/__init__.py](../apps/core/src/jarvis_core/tools/__init__.py) | 39 | Tool dispatcher. |
| [apps/core/src/jarvis_core/tools/activity.py](../apps/core/src/jarvis_core/tools/activity.py) | 47 | Per-turn tool-activity notifications (Phase 4.2.1). |
| [apps/core/src/jarvis_core/tools/attachment.py](../apps/core/src/jarvis_core/tools/attachment.py) | 50 | Per-turn attachment channel (Phase 4.2.3, on-demand path). |
| [apps/core/src/jarvis_core/tools/base.py](../apps/core/src/jarvis_core/tools/base.py) | 109 | Tool contract. |
| [apps/core/src/jarvis_core/tools/builtins/__init__.py](../apps/core/src/jarvis_core/tools/builtins/__init__.py) | 74 | Builtin tools shipped with the core. |
| [apps/core/src/jarvis_core/tools/builtins/app_launch.py](../apps/core/src/jarvis_core/tools/builtins/app_launch.py) | 133 | AppLaunchTool — launch a desktop application by friendly alias. |
| [apps/core/src/jarvis_core/tools/builtins/browser/__init__.py](../apps/core/src/jarvis_core/tools/builtins/browser/__init__.py) | 23 | Browser automation tools — BrowserOS MCP backend. |
| [apps/core/src/jarvis_core/tools/builtins/browser/actor.py](../apps/core/src/jarvis_core/tools/builtins/browser/actor.py) | 488 | Conversation-owned browser observations, scoped effects and task evidence. |
| [apps/core/src/jarvis_core/tools/builtins/browser/click.py](../apps/core/src/jarvis_core/tools/builtins/browser/click.py) | 72 | BrowserClickTool — click an element by its snapshot ref (BrowserOS MCP). |
| [apps/core/src/jarvis_core/tools/builtins/browser/close.py](../apps/core/src/jarvis_core/tools/builtins/browser/close.py) | 37 | BrowserCloseTool — shut down the active browser session. |
| [apps/core/src/jarvis_core/tools/builtins/browser/evidence.py](../apps/core/src/jarvis_core/tools/builtins/browser/evidence.py) | 38 | Narrow postconditions checked against observed URLs, never model prose. |
| [apps/core/src/jarvis_core/tools/builtins/browser/extract.py](../apps/core/src/jarvis_core/tools/builtins/browser/extract.py) | 91 | BrowserExtractTool — read the current page's content as text (BrowserOS MCP). |
| [apps/core/src/jarvis_core/tools/builtins/browser/fill.py](../apps/core/src/jarvis_core/tools/builtins/browser/fill.py) | 65 | BrowserFillTool — type into an element by its snapshot ref (BrowserOS MCP). |
| [apps/core/src/jarvis_core/tools/builtins/browser/open.py](../apps/core/src/jarvis_core/tools/builtins/browser/open.py) | 102 | BrowserOpenTool — navigate the browser to a URL (BrowserOS MCP). |
| [apps/core/src/jarvis_core/tools/builtins/browser/screenshot.py](../apps/core/src/jarvis_core/tools/builtins/browser/screenshot.py) | 59 | BrowserScreenshotTool — send the owner a picture of the current page. |
| [apps/core/src/jarvis_core/tools/builtins/browser/select.py](../apps/core/src/jarvis_core/tools/builtins/browser/select.py) | 21 | Record an observed entity for follow-ups without clicking it. |
| [apps/core/src/jarvis_core/tools/builtins/browser/session.py](../apps/core/src/jarvis_core/tools/builtins/browser/session.py) | 850 | Browser session — BrowserOS MCP client (process-level singleton). |
| [apps/core/src/jarvis_core/tools/builtins/browser/snapshot.py](../apps/core/src/jarvis_core/tools/builtins/browser/snapshot.py) | 60 | BrowserSnapshotTool — accessibility-tree snapshot of the page. |
| [apps/core/src/jarvis_core/tools/builtins/code_run/__init__.py](../apps/core/src/jarvis_core/tools/builtins/code_run/__init__.py) | 7 | Sandboxed code execution via Docker. |
| [apps/core/src/jarvis_core/tools/builtins/code_run/runner.py](../apps/core/src/jarvis_core/tools/builtins/code_run/runner.py) | 111 | Docker-based sandboxed code runner. |
| [apps/core/src/jarvis_core/tools/builtins/code_run/tool.py](../apps/core/src/jarvis_core/tools/builtins/code_run/tool.py) | 79 | CodeRunTool — execute code snippets in an isolated Docker container. |
| [apps/core/src/jarvis_core/tools/builtins/coding_agent/__init__.py](../apps/core/src/jarvis_core/tools/builtins/coding_agent/__init__.py) | 9 | Coding agent tools — background CLI delegation. |
| [apps/core/src/jarvis_core/tools/builtins/coding_agent/backends.py](../apps/core/src/jarvis_core/tools/builtins/coding_agent/backends.py) | 151 | CLI backend runners for the coding agent. |
| [apps/core/src/jarvis_core/tools/builtins/coding_agent/jobs.py](../apps/core/src/jarvis_core/tools/builtins/coding_agent/jobs.py) | 82 | Background coding-agent job store. |
| [apps/core/src/jarvis_core/tools/builtins/coding_agent/tool.py](../apps/core/src/jarvis_core/tools/builtins/coding_agent/tool.py) | 212 | CodingAgentTool — delegate long coding tasks to a CLI coding agent. |
| [apps/core/src/jarvis_core/tools/builtins/file_ops.py](../apps/core/src/jarvis_core/tools/builtins/file_ops.py) | 131 | File I/O tools sandboxed to the configured workspace. |
| [apps/core/src/jarvis_core/tools/builtins/get_time.py](../apps/core/src/jarvis_core/tools/builtins/get_time.py) | 96 | Read-only clock tool. |
| [apps/core/src/jarvis_core/tools/builtins/google_calendar.py](../apps/core/src/jarvis_core/tools/builtins/google_calendar.py) | 89 | Google Calendar tools. |
| [apps/core/src/jarvis_core/tools/builtins/google_drive.py](../apps/core/src/jarvis_core/tools/builtins/google_drive.py) | 131 | Google Drive tools (3d.3). |
| [apps/core/src/jarvis_core/tools/builtins/google_gmail.py](../apps/core/src/jarvis_core/tools/builtins/google_gmail.py) | 158 | Google Gmail tools (3d.2). |
| [apps/core/src/jarvis_core/tools/builtins/knowledge_search.py](../apps/core/src/jarvis_core/tools/builtins/knowledge_search.py) | 58 | KnowledgeSearchTool — semantic search over ingested documents. |
| [apps/core/src/jarvis_core/tools/builtins/recall.py](../apps/core/src/jarvis_core/tools/builtins/recall.py) | 51 | Memory recall tool. |
| [apps/core/src/jarvis_core/tools/builtins/shell.py](../apps/core/src/jarvis_core/tools/builtins/shell.py) | 91 | ShellRunTool — execute a shell command inside the configured workspace. |
| [apps/core/src/jarvis_core/tools/builtins/web_fetch.py](../apps/core/src/jarvis_core/tools/builtins/web_fetch.py) | 122 | WebFetchTool — fetch a URL and return readable text. |
| [apps/core/src/jarvis_core/tools/builtins/web_search.py](../apps/core/src/jarvis_core/tools/builtins/web_search.py) | 97 | WebSearchTool — search the web via DuckDuckGo. |
| [apps/core/src/jarvis_core/tools/cli_agent.py](../apps/core/src/jarvis_core/tools/cli_agent.py) | 225 | CLI agent runner — delegates real-time queries to opencode. |
| [apps/core/src/jarvis_core/tools/dispatcher.py](../apps/core/src/jarvis_core/tools/dispatcher.py) | 241 | Tool registry + dispatcher. |
| [apps/core/src/jarvis_core/tools/realtime_fast.py](../apps/core/src/jarvis_core/tools/realtime_fast.py) | 202 | Fast-path realtime lookups: direct public APIs instead of the opencode agent. |
| [apps/core/src/jarvis_core/tools/schema.py](../apps/core/src/jarvis_core/tools/schema.py) | 43 | Helpers for converting Tool definitions to LLM-specific wire formats. |
| [apps/core/src/jarvis_core/tools/session_consent.py](../apps/core/src/jarvis_core/tools/session_consent.py) | 42 | Session-scoped consent memory for `confirm` tools. |
| [apps/core/src/jarvis_core/tts/__init__.py](../apps/core/src/jarvis_core/tts/__init__.py) | 7 | TTS (text-to-speech) package. |
| [apps/core/src/jarvis_core/tts/api.py](../apps/core/src/jarvis_core/tts/api.py) | 56 | FastAPI routes for TTS: POST /v1/tts/synthesize → audio/wav. |
| [apps/core/src/jarvis_core/tts/base.py](../apps/core/src/jarvis_core/tts/base.py) | 36 | TTS engine interface. |
| [apps/core/src/jarvis_core/tts/edge_tts_engine.py](../apps/core/src/jarvis_core/tts/edge_tts_engine.py) | 91 | EdgeTTS engine — free Microsoft neural TTS via the Edge browser speech API. |
| [apps/core/src/jarvis_core/tts/factory.py](../apps/core/src/jarvis_core/tts/factory.py) | 68 | Config-driven TTS engine selection. |
| [apps/core/src/jarvis_core/tts/kokoro_engine.py](../apps/core/src/jarvis_core/tts/kokoro_engine.py) | 129 | Kokoro TTS engine — local, high-quality neural voices via kokoro-onnx. |
| [apps/core/src/jarvis_core/tts/piper.py](../apps/core/src/jarvis_core/tts/piper.py) | 102 | Piper TTS engine — wraps the `piper` CLI binary via subprocess. |
| [apps/core/src/jarvis_core/wakeword/__init__.py](../apps/core/src/jarvis_core/wakeword/__init__.py) | 6 | Wake-word detection package. |
| [apps/core/src/jarvis_core/wakeword/base.py](../apps/core/src/jarvis_core/wakeword/base.py) | 43 | Wake-word detector interface. |
| [apps/core/src/jarvis_core/wakeword/openwakeword.py](../apps/core/src/jarvis_core/wakeword/openwakeword.py) | 93 | openWakeWord detector implementation. |
| [apps/host-client/src/jarvis_host/__init__.py](../apps/host-client/src/jarvis_host/__init__.py) | 1 | Jarvis host-client — voice loop for the Hub PC. |
| [apps/host-client/src/jarvis_host/_whisper_features.py](../apps/host-client/src/jarvis_host/_whisper_features.py) | 176 | Numpy-only Whisper-style log-mel feature extraction for Smart Turn v3. |
| [apps/host-client/src/jarvis_host/ambient/__init__.py](../apps/host-client/src/jarvis_host/ambient/__init__.py) | 8 | Jarvis ambient / meeting mode — host-client side. |
| [apps/host-client/src/jarvis_host/ambient/audio_capture.py](../apps/host-client/src/jarvis_host/ambient/audio_capture.py) | 240 | AmbientCapture — captures system audio (loopback/monitor) + mic simultaneously. |
| [apps/host-client/src/jarvis_host/ambient/diarization.py](../apps/host-client/src/jarvis_host/ambient/diarization.py) | 57 | Lightweight speaker diarization — classifies each audio segment as owner or other. |
| [apps/host-client/src/jarvis_host/ambient/runner.py](../apps/host-client/src/jarvis_host/ambient/runner.py) | 166 | AmbientRunner — top-level ambient/meeting mode controller. |
| [apps/host-client/src/jarvis_host/ambient/transcript_stream.py](../apps/host-client/src/jarvis_host/ambient/transcript_stream.py) | 158 | TranscriptStream — continuous audio segmentation → STT → diarization. |
| [apps/host-client/src/jarvis_host/capture.py](../apps/host-client/src/jarvis_host/capture.py) | 214 | Microphone capture — bridges sounddevice callbacks into an asyncio queue. |
| [apps/host-client/src/jarvis_host/config.py](../apps/host-client/src/jarvis_host/config.py) | 201 | Host-client runtime configuration. |
| [apps/host-client/src/jarvis_host/loop.py](../apps/host-client/src/jarvis_host/loop.py) | 532 | Voice loop — the main state machine connecting all Phase 2 components. |
| [apps/host-client/src/jarvis_host/main.py](../apps/host-client/src/jarvis_host/main.py) | 516 | CLI entry points for the host-client. |
| [apps/host-client/src/jarvis_host/player.py](../apps/host-client/src/jarvis_host/player.py) | 162 | Audio playback — plays WAV bytes through sounddevice. |
| [apps/host-client/src/jarvis_host/transcript_filter.py](../apps/host-client/src/jarvis_host/transcript_filter.py) | 82 | Whisper silence-hallucination filter. |
| [apps/host-client/src/jarvis_host/turn.py](../apps/host-client/src/jarvis_host/turn.py) | 103 | Smart Turn v3 — semantic end-of-turn detection via onnxruntime (KI-34 Fase C.2). |
| [apps/host-client/src/jarvis_host/vad.py](../apps/host-client/src/jarvis_host/vad.py) | 122 | Silero VAD — speech-probability endpointing via onnxruntime. |
| [apps/mobile-pwa/app/layout.tsx](../apps/mobile-pwa/app/layout.tsx) | 35 |  |
| [apps/mobile-pwa/app/page.tsx](../apps/mobile-pwa/app/page.tsx) | 22 |  |
| [apps/mobile-pwa/components/Chat.tsx](../apps/mobile-pwa/components/Chat.tsx) | 735 |  |
| [apps/mobile-pwa/components/Pairing.tsx](../apps/mobile-pwa/components/Pairing.tsx) | 90 |  |
| [apps/mobile-pwa/components/ServiceWorker.tsx](../apps/mobile-pwa/components/ServiceWorker.tsx) | 16 |  |
| [apps/mobile-pwa/lib/gateway.ts](../apps/mobile-pwa/lib/gateway.ts) | 86 |  |
| [apps/mobile-pwa/lib/voice.ts](../apps/mobile-pwa/lib/voice.ts) | 205 |  |
| [apps/mobile-pwa/next.config.mjs](../apps/mobile-pwa/next.config.mjs) | 10 |  |
| [apps/mobile-pwa/public/sw.js](../apps/mobile-pwa/public/sw.js) | 62 |  |
| [apps/mobile-pwa/scripts/gen-icons.sh](../apps/mobile-pwa/scripts/gen-icons.sh) | 13 |  |
| [apps/tui/src/jarvis_tui/__init__.py](../apps/tui/src/jarvis_tui/__init__.py) | 1 | Jarvis TUI — Textual-based full-screen terminal interface. |
| [apps/tui/src/jarvis_tui/app.py](../apps/tui/src/jarvis_tui/app.py) | 1157 | JarvisApp — full-screen Textual TUI for the Jarvis assistant. |
| [apps/tui/src/jarvis_tui/main.py](../apps/tui/src/jarvis_tui/main.py) | 66 | Entry point for the `jarvis-tui` script. |
| [apps/tui/src/jarvis_tui/render.py](../apps/tui/src/jarvis_tui/render.py) | 34 | Chunked render — simulate token-by-token streaming from a full response. |
| [apps/tui/src/jarvis_tui/theme.py](../apps/tui/src/jarvis_tui/theme.py) | 127 | Jarvis TUI colour palette and CSS constants. |
| [apps/tui/src/jarvis_tui/voice.py](../apps/tui/src/jarvis_tui/voice.py) | 585 | VoiceController — manages the voice pipeline for the TUI. |
| [apps/tui/src/jarvis_tui/widgets/__init__.py](../apps/tui/src/jarvis_tui/widgets/__init__.py) | 6 |  |
| [apps/tui/src/jarvis_tui/widgets/conversation.py](../apps/tui/src/jarvis_tui/widgets/conversation.py) | 228 | ConversationPane — scrollable message history with streaming cursor. |
| [apps/tui/src/jarvis_tui/widgets/log_drawer.py](../apps/tui/src/jarvis_tui/widgets/log_drawer.py) | 58 | LogDrawer — collapsible audit/meta pane at the bottom. |
| [apps/tui/src/jarvis_tui/widgets/neural_core.py](../apps/tui/src/jarvis_tui/widgets/neural_core.py) | 236 | NeuralCore — the animated 'brain' orb that is Jarvis's physical presence. |
| [apps/tui/src/jarvis_tui/widgets/system_panel.py](../apps/tui/src/jarvis_tui/widgets/system_panel.py) | 219 | SystemPanel — right-docked HUD telemetry panel. |
| [scripts/check-no-secrets.sh](../scripts/check-no-secrets.sh) | 49 |  |
| [scripts/check_apps.py](../scripts/check_apps.py) | 67 | Run all Python app test suites in isolated temporary data directories. |
| [scripts/demo_memory.py](../scripts/demo_memory.py) | 90 | Phase 1.2 demo — insert mock turns, recall one, verify encryption at rest. |
| [scripts/evaluate_browser.py](../scripts/evaluate_browser.py) | 549 | Measure synthetic BrowserOS workflows; optional local-only LLM diagnostic. |
| [scripts/extract-browseros.sh](../scripts/extract-browseros.sh) | 47 |  |
| [scripts/history_memory.py](../scripts/history_memory.py) | 82 | Reconcile the configured local history index; print counts/status only. |
| [scripts/index_project.py](../scripts/index_project.py) | 201 | Build a local, dependency-free navigation index from versioned project text. |
| [scripts/install-macos.sh](../scripts/install-macos.sh) | 60 |  |
| [scripts/install-systemd.sh](../scripts/install-systemd.sh) | 25 |  |
| [scripts/review_probes.py](../scripts/review_probes.py) | 270 | Reproduce selected audit findings using synthetic inputs and fake transports. |
| [scripts/setup-keyring-unlock.sh](../scripts/setup-keyring-unlock.sh) | 40 |  |
| [scripts/smoke_browser.py](../scripts/smoke_browser.py) | 136 | Live BrowserOS contract on localhost fixtures; never opens an owner account. |
| [scripts/smoke_history.py](../scripts/smoke_history.py) | 252 | ES/EN semantic acceptance with pinned local model and isolated encrypted SQL. |
| [scripts/smoke_preferences.py](../scripts/smoke_preferences.py) | 126 | Exercise real local inference with synthetic preferences in a temporary DB. |
| [scripts/systemd/wait-for-host-ip.sh](../scripts/systemd/wait-for-host-ip.sh) | 40 |  |

## Test inventory

| Application | Indexed test files |
|---|---:|
| apps/core | 73 |
| apps/host-client | 16 |
| apps/tui | 10 |

Test file counts include fixtures and package initializers. Test results are recorded separately in the audit; a file count is not coverage.
