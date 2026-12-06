#!/bin/bash
# Asks for the Anthropic API key without showing it and stores it in .env
# (git-ignored, readable only by you). The key is never printed or logged.
set -euo pipefail
cd "$(dirname "$0")/.."

read -rsp "Paste your Anthropic API key (input is hidden), then press Enter: " key
echo
if [ -z "$key" ]; then
  echo "No key entered; nothing changed."
  exit 1
fi

umask 077
tmp=$(mktemp .env.tmp.XXXXXX)
grep -v '^ANTHROPIC_API_KEY=' .env > "$tmp" 2>/dev/null || true
printf 'ANTHROPIC_API_KEY=%s\n' "$key" >> "$tmp"
mv "$tmp" .env
chmod 600 .env
unset key
echo "Saved to $(pwd)/.env (permissions 600, git-ignored). You can close this tab."
