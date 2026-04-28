# ADR 0008 — systemd user service for autostart

- **Date:** 2026-04-28
- **Status:** Accepted

## Context

Host runs Arch Linux. Jarvis must start on boot, restart on failure, and log in a structured way.

## Decision

**systemd user unit** (`~/.config/systemd/user/jarvis.service`), enabled with `loginctl enable-linger javier` so it runs without an active login session.

- `Type=notify` (orchestrator notifies readiness via `sd_notify`).
- `Restart=on-failure`, `RestartSec=5`.
- Logs to journald with structured JSON (parsed by `journalctl -o json`).
- Resource limits: `MemoryMax=12G`, `CPUWeight=80` (leaves headroom for desktop work).
- `EnvironmentFile=%h/coding/jarvis/.env`.

User-level (not system-level) because:
- Jarvis acts on the user's behalf, accesses user files, doesn't need root.
- Easier permissions story (no special user/group, no PAM gymnastics).
- Lingering covers the "runs without login" requirement.

## Alternatives considered

- **System unit with a `jarvis` user.** Adds privilege isolation but complicates access to user data, GPU, audio devices. Reconsider when migrating to a dedicated server (Phase 6+).
- **`tmux` / `screen` shim.** Rejected: no supervision, no journald integration, fragile.
- **Docker Compose.** Worth considering for parts (sandbox runner) but not the main orchestrator yet — direct GPU access and PulseAudio integration are simpler outside containers.

## Consequences

- `scripts/install-systemd.sh` ships the unit template and enables it.
- Health endpoint `/healthz` returns process and dependency status; checked on systemd start.
- Phase 6 hardens: log rotation, watchdog timeout, automatic backup hooks.
