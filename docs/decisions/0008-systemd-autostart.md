# ADR 0008 — systemd user service for autostart

- **Date:** 2026-04-28
- **Status:** Accepted · **Updated 2026-08-11** (launchd macOS added; macOS is now the hub)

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

## Update 2026-08-11 — macOS hub uses launchd

The owner's primary machine is now a **MacBook Pro (macOS)**; the Arch desktop is
demoted to spare. The same lifecycle contract (start at login, restart on failure,
structured logs) maps to **launchd**:

- **Unit:** `~/Library/LaunchAgents/com.jarvis.core.plist`, installed by
  `scripts/install-macos.sh`.
  - `RunAtLoad=true` + `KeepAlive={SuccessfulExit=false}` → start at login,
    restart on crash (equivalent of `Restart=on-failure`).
  - `StandardOutPath` / `StandardErrorPath` → `~/Library/Logs/jarvis-core.{out,err}.log`
    (launchd has no journald; logs are files + the app's own structured logging).
  - `EnvironmentVariables` → reads `.env` (script expands it into the plist, or the
    orchestrator loads `.env` itself — see install script).
  - `LimitLoadToSessionType=Aqua` → runs inside the user's login session, so GUI
    children (BrowserOS) can open windows directly — no display-env injection needed.
- **Behavioral caveat:** a laptop hub is only "on" while open/awake. True 24/7
  availability belongs to the dedicated server (parked in TO DO — owner has a VPS;
  see roadmap §6.5 and PROGRESS.md). launchd gives best-effort uptime: always-on
  while the machine is awake, restart on crash.
- **Unchanged:** secrets stay in `.env` (gitignored), never in the repo.

## Alternatives considered

- **System unit with a `jarvis` user.** Adds privilege isolation but complicates access to user data, GPU, audio devices. Reconsider when migrating to a dedicated server (Phase 6+).
- **`tmux` / `screen` shim.** Rejected: no supervision, no journald integration, fragile.
- **Docker Compose.** Worth considering for parts (sandbox runner) but not the main orchestrator yet — direct GPU access and PulseAudio integration are simpler outside containers.

## Consequences

- `scripts/install-systemd.sh` ships the unit template and enables it (Linux nodes).
- `scripts/install-macos.sh` ships the launchd plist and loads it (macOS hub).
- Health endpoint `/healthz` returns process and dependency status; checked on start.
- Phase 6 hardens: log rotation, watchdog timeout, automatic backup hooks.
