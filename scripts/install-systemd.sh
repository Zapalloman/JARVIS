#!/usr/bin/env bash
# Install the Jarvis Core systemd user unit (ADR 0008).
# Usage: scripts/install-systemd.sh
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
UNIT_SRC="$REPO_ROOT/scripts/systemd/jarvis-core.service"
UNIT_DIR="$HOME/.config/systemd/user"

if [[ ! -x "$REPO_ROOT/apps/core/.venv/bin/jarvis-core" ]]; then
  echo "✗ apps/core/.venv/bin/jarvis-core no existe — corre 'uv sync' en apps/core primero." >&2
  exit 1
fi

mkdir -p "$UNIT_DIR"
cp "$UNIT_SRC" "$UNIT_DIR/jarvis-core.service"
systemctl --user daemon-reload
systemctl --user enable --now jarvis-core.service

# Run without an active login session (24/7).
loginctl enable-linger "$USER" || echo "⚠ enable-linger falló — el servicio morirá al cerrar sesión." >&2

echo "✓ jarvis-core.service instalado y arrancado."
echo "  Estado:  systemctl --user status jarvis-core"
echo "  Logs:    journalctl --user -u jarvis-core -f"
