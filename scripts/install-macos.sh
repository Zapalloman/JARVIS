#!/usr/bin/env bash
# Install the Jarvis Core launchd LaunchAgent (ADR 0008, macOS hub).
# Usage: scripts/install-macos.sh
# Uninstall: launchctl bootout gui/$UID "$HOME/Library/LaunchAgents/com.jarvis.core.plist"
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PLIST="$HOME/Library/LaunchAgents/com.jarvis.core.plist"
LABEL="com.jarvis.core"
BIN="$REPO_ROOT/apps/core/.venv/bin/jarvis-core"

if [[ ! -x "$BIN" ]]; then
  echo "✗ $BIN no existe — corre 'uv sync --extra mcp --extra dev' en apps/core primero." >&2
  exit 1
fi

if [[ ! -f "$REPO_ROOT/.env" ]]; then
  echo "⚠ $REPO_ROOT/.env no existe — Jarvis arrancará sin claves (solo /healthz)." >&2
fi

# Canvas (solo lectura): su programa va en un entorno aparte, con versiones fijas.
if grep -q '^CANVAS_API_TOKEN=.' "$REPO_ROOT/.env" 2>/dev/null; then
  uv sync --quiet --locked --project "$REPO_ROOT/integrations/canvas"
fi

mkdir -p "$HOME/Library/LaunchAgents" "$HOME/Library/Logs"

# Generamos el plist con plistlib (sin errores de escaping XML a mano).
# WorkingDirectory = apps/core (donde Settings busca el .env del repo root).
python3 - "$REPO_ROOT" "$LABEL" "$BIN" "$HOME" "$PLIST" <<'PY'
import plistlib
import sys

repo_root, label, bin_path, home, plist_path = sys.argv[1:]

launchd = {
    "Label": label,
    "ProgramArguments": [bin_path],
    "WorkingDirectory": f"{repo_root}/apps/core",
    "RunAtLoad": True,
    # Restart on crash only (KeepAlive semantics for Restart=on-failure).
    "KeepAlive": {"SuccessfulExit": False},
    # Inside the user's Aqua login session so GUI children (BrowserOS) can open.
    "LimitLoadToSessionType": "Aqua",
    "StandardOutPath": f"{home}/Library/Logs/jarvis-core.out.log",
    "StandardErrorPath": f"{home}/Library/Logs/jarvis-core.err.log",
    "ProcessType": "Background",
}

with open(plist_path, "wb") as f:
    plistlib.dump(launchd, f)
print(f"✓ plist escrito en {plist_path}")
PY

# Load (or reload) the agent without a reboot.
launchctl bootout "gui/$(id -u)" "$PLIST" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$PLIST"

echo "✓ $LABEL instalado y arrancado (launchd)."
echo "  Estado: launchctl print gui/\$(id -u)/$LABEL"
echo "  Logs:   tail -f ~/Library/Logs/jarvis-core.{out,err}.log"
echo "  Health: curl -s http://127.0.0.1:8765/healthz"
echo ""
echo "Nota (laptop hub): Jarvis corre mientras el Mac esté despierto; un servidor"
echo "24/7 dedicado queda en TO DO (VPS del dueño, roadmap §6.5)."
