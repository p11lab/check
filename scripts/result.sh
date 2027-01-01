#!/usr/bin/env bash
# The outputs of the checker become those of the action. No result is an error, never a pass.
# shellcheck source=scripts/common.sh
. "$(dirname -- "${BASH_SOURCE[0]}")/common.sh"

results="$P11LAB_REPORT_DIR/outputs.txt"
if [[ -f "$results" ]]; then
  tr -d '\r' < "$results" >> "$GITHUB_OUTPUT"
  headline=$(sed -n 's/^headline=//p' "$results")
  grep -q '^result=pass' "$results" || printf '::error title=PKCS #11::%s\n' "${headline//%/%25}"
  exit 0
fi
output result error
output incomplete true
output headline "${P11LAB_ERROR:-pkcs11-check ended without a result: see the log of its step}"
exit 2
