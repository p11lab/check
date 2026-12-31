#!/usr/bin/env bash
set -euo pipefail
# shellcheck source=scripts/common.sh
. "$GITHUB_ACTION_PATH/scripts/common.sh"

checker=${P11LAB_CHECKER:?checker input is required}
venv=$(new_report_dir p11lab-check-venv)
if ! tools=$(install_checker "$checker" "$venv"); then
  echo '::error::could not install pkcs11-check for KAT setup'
  exit 1
fi
bin=$(printf '%s\n' "$tools" | sed -n '1p')
cmd=("$bin")
if [[ "$checker" != installed ]]; then
  cmd+=(-m pkcs11_check)
fi

# A missing or incompatible lookup key means the CLI will fetch in its normal phase.
lookup=$("${cmd[@]}" fetch-data --snapshot-key all) || lookup='{}'
key=$(jq -er 'select(.status == "lookup") | .cache_key | select(type == "string")' <<< "$lookup") || key=''
if [[ "$key" =~ ^[A-Za-z0-9][A-Za-z0-9._-]{0,200}$ ]]; then
  printf 'kat-key=%s\nkat-dir=%s/p11lab-check-kat/%s\n' "$key" "$RUNNER_TEMP" "$key" >> "$GITHUB_OUTPUT"
fi
printf 'checker-bin=%s\n' "$bin" >> "$GITHUB_OUTPUT"
