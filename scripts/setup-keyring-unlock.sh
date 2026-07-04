#!/usr/bin/env bash
# Unlock the GNOME keyring automatically at TTY login (Arch, no display manager).
#
# Why: BrowserOS (Chromium) encrypts cookies/passwords with the keyring; when
# it's locked, launching the browser pops a blocking password dialog — which
# breaks driving the PC from the phone (Phase 4.2 feedback, 2026-07-04).
#
# What it does: adds pam_gnome_keyring.so to /etc/pam.d/login so the keyring
# is unlocked with your login password when you log in on the TTY.
#
# Requires: your keyring password == your login password. If they differ,
# change the keyring password with `seahorse` (Contraseñas → Inicio de sesión
# → clic derecho → Cambiar contraseña) to match your login one.
#
# Run manually (needs sudo, asks for your password):
#   sudo bash scripts/setup-keyring-unlock.sh

set -euo pipefail

PAM_FILE=/etc/pam.d/login
AUTH_LINE="auth       optional     pam_gnome_keyring.so"
SESSION_LINE="session    optional     pam_gnome_keyring.so auto_start"

if [[ $EUID -ne 0 ]]; then
    echo "Run with sudo: sudo bash $0" >&2
    exit 1
fi

if grep -q "pam_gnome_keyring" "$PAM_FILE"; then
    echo "pam_gnome_keyring already configured in $PAM_FILE — nothing to do."
    exit 0
fi

cp "$PAM_FILE" "$PAM_FILE.bak.$(date +%Y%m%d%H%M%S)"
printf '%s\n%s\n' "$AUTH_LINE" "$SESSION_LINE" >> "$PAM_FILE"

echo "Done. Backup left next to $PAM_FILE."
echo "Takes effect on your next TTY login (log out and back in)."
echo "If the keyring still prompts, its password differs from your login"
echo "password — fix it with seahorse (see header comment)."
