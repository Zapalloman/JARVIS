#!/usr/bin/env bash
# ExecStartPre helper for jarvis-core.service (KI-41).
#
# The gateway binds JARVIS_HOST, which on the Hub is the Tailscale IP; at boot
# tailscaled may not have assigned it yet and the bind dies with
# "[Errno 99] cannot assign requested address". A user unit cannot order
# itself After= the *system* tailscaled.service, so instead we wait here until
# the address exists on some interface before letting the gateway start.
#
# Usage: wait-for-host-ip.sh [path/to/.env] [timeout-seconds]
# Exits 0 immediately when JARVIS_HOST is unset, a wildcard/loopback, or not
# an IP literal. On timeout it also exits 0 — the gateway then fails with the
# real error and Restart=on-failure keeps retrying, same as today.
set -u

ENV_FILE="${1:-$HOME/coding/jarvis/.env}"
TIMEOUT="${2:-90}"

HOST="${JARVIS_HOST:-}"
if [[ -z "$HOST" && -f "$ENV_FILE" ]]; then
  HOST="$(sed -n 's/^JARVIS_HOST=[\"'\'']\?//p' "$ENV_FILE" | sed 's/[\"'\''].*//;s/[[:space:]]*#.*//;s/[[:space:]]*$//' | tail -1)"
fi

case "$HOST" in
  "" | 0.0.0.0 | :: | 127.* | localhost) exit 0 ;;
esac
# Only IP literals can be looked up on interfaces; hostnames start right away.
if [[ ! "$HOST" =~ ^[0-9a-fA-F.:]+$ ]]; then
  exit 0
fi

for ((i = 0; i < TIMEOUT; i++)); do
  if [[ -n "$(ip -o addr show to "$HOST" 2>/dev/null)" ]]; then
    exit 0
  fi
  sleep 1
done

echo "warning: $HOST not assigned after ${TIMEOUT}s — starting anyway" >&2
exit 0
