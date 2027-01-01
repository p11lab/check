#!/usr/bin/env bash
# Put the page of the checker, or the reason why there is none, on the page of the run.
# shellcheck source=scripts/common.sh
. "$(dirname -- "${BASH_SOURCE[0]}")/common.sh"

{
  if [[ -f "$P11LAB_REPORT_DIR/summary.md" ]]; then
    cat "$P11LAB_REPORT_DIR/summary.md"
  else
    printf '**SETUP ERROR** · %s\n' "$P11LAB_HEADLINE"
  fi
  if [[ -n "$P11LAB_ARTIFACT_URL" ]]; then
    printf '\n[Full report](%s)\n' "$P11LAB_ARTIFACT_URL"
  fi
} >> "$GITHUB_STEP_SUMMARY"
