#!/usr/bin/env bash
# Regenerate the PWA icon PNGs from the SVG sources. Requires rsvg-convert.
# The PNGs are committed (the Next.js build only copies public/ as-is).
set -euo pipefail
cd "$(dirname "$0")/../public"

rsvg-convert -w 192 -h 192 icon.svg -o icon-192.png
rsvg-convert -w 512 -h 512 icon.svg -o icon-512.png
rsvg-convert -w 512 -h 512 icon-maskable.svg -o icon-maskable-512.png
rsvg-convert -w 180 -h 180 icon.svg -o apple-touch-icon.png

echo "icons regenerated:"
ls -la icon-192.png icon-512.png icon-maskable-512.png apple-touch-icon.png
