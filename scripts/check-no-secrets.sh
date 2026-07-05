#!/usr/bin/env bash
# Refuses commits containing apparent secrets or PII.
# Runs against the staged diff. Add patterns as you discover them.

set -euo pipefail

# Get staged diff (added/modified content only).
DIFF=$(git diff --cached --diff-filter=AM)

if [[ -z "${DIFF}" ]]; then
    exit 0
fi

# Patterns: name → regex
# "generic API key" requires the value to end at a quote/space/EOL — a long
# identifier followed by "(" is a function call, not a literal secret
# (false positive: `token = set_activity_notifier(...)`, 2026-07-05).
declare -A PATTERNS=(
    ["generic API key"]='(api[_-]?key|secret|password|token|bearer)["'"'"' ]*[:=][ "'"'"']*[A-Za-z0-9+/_-]{20,}($|[^(A-Za-z0-9+/_-])'
    ["AWS access key"]='AKIA[0-9A-Z]{16}'
    ["GitHub token"]='gh[pousr]_[A-Za-z0-9]{36,}'
    ["Anthropic key"]='sk-ant-[A-Za-z0-9_-]{20,}'
    ["OpenAI key"]='sk-[A-Za-z0-9]{32,}'
    ["Google API key"]='AIza[0-9A-Za-z_-]{35}'
    ["Private key block"]='-----BEGIN [A-Z ]*PRIVATE KEY-----'
    ["JWT-like"]='eyJ[A-Za-z0-9_-]{20,}\.eyJ[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{20,}'
)

FOUND=0
for name in "${!PATTERNS[@]}"; do
    pattern="${PATTERNS[$name]}"
    # -e keeps patterns that start with "-" (the private-key block) from
    # being parsed as grep options.
    matches=$(echo "${DIFF}" | grep -E -i -e "${pattern}" || true)
    if [[ -n "${matches}" ]]; then
        echo "✗ Possible secret detected: ${name}"
        echo "${matches}" | head -5 | sed 's/^/    /'
        FOUND=1
    fi
done

if [[ "${FOUND}" -eq 1 ]]; then
    echo
    echo "Commit refused. Either remove the secret, or — if it's a false positive —"
    echo "narrow the pattern in scripts/check-no-secrets.sh and document why."
    exit 1
fi

exit 0
