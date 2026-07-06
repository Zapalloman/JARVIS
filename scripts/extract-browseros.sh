#!/usr/bin/env bash
# Pre-extract the BrowserOS AppImage so Jarvis cold-launches skip the
# per-launch APPIMAGE_EXTRACT_AND_RUN extraction (~seconds on every start).
#
# Extracts to <AppImage-dir>/<name>.extracted/squashfs-root/ — the layout
# jarvis-core's browser session auto-detects (_resolve_appimage). Idempotent:
# re-run after updating the AppImage; a fresh extraction is skipped unless
# --force is given.
#
# Usage: scripts/extract-browseros.sh [path/to/BrowserOS.AppImage] [--force]
set -euo pipefail

APPIMAGE="${HOME}/apps/BrowserOS.AppImage"
FORCE=0
for arg in "$@"; do
  case "$arg" in
    --force) FORCE=1 ;;
    *) APPIMAGE="$arg" ;;
  esac
done

if [[ ! -f "$APPIMAGE" ]]; then
  echo "error: AppImage not found: $APPIMAGE" >&2
  exit 1
fi
APPIMAGE="$(realpath "$APPIMAGE")"
DEST="${APPIMAGE%.AppImage}.extracted"
APPRUN="$DEST/squashfs-root/AppRun"

if [[ "$FORCE" -eq 0 && -f "$APPRUN" && "$APPRUN" -nt "$APPIMAGE" ]]; then
  echo "already fresh: $APPRUN (newer than the AppImage; use --force to redo)"
  exit 0
fi

TMP="$(mktemp -d "${DEST}.tmp.XXXXXX")"
trap 'rm -rf "$TMP"' EXIT
echo "extracting $APPIMAGE …"
(cd "$TMP" && "$APPIMAGE" --appimage-extract >/dev/null)

rm -rf "$DEST"
mkdir -p "$DEST"
mv "$TMP/squashfs-root" "$DEST/squashfs-root"
# The freshness check compares AppRun vs AppImage mtimes; stamp it explicitly
# so the comparison never depends on what mtimes the extractor preserved.
touch "$APPRUN"
echo "done: $APPRUN"
echo "jarvis-core will now launch the extracted build automatically."
