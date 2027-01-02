#!/usr/bin/env bash
# Put the page of the checker, or the reason why there is none, on the page of the run.
. "${BASH_SOURCE%/*}/common.sh"

# Of the mechanisms, the families with something wrong or refused are open. All would be too long.
edits=(-e 's/^<details>(<summary>Mechanisms<)/<details open>\1/'
  -e 's/^<details>(<summary><b>[^<]*<\/b> · [0-9]+ · .*(❌|⛔) [0-9])/<details open>\1/')
if only_collected "$P11LAB_REPORT_DIR/outputs.txt"; then
  edits+=(-e '1s/^# CI (PASS|FAIL)( (-|·) REVIEW)?/# Complete/' -e 's/^- \*\*blocks\*\*:/- to look at:/')
fi

{
  if [[ -f "$P11LAB_REPORT_DIR/summary.md" ]]; then
    sed -E "${edits[@]}" "$P11LAB_REPORT_DIR/summary.md"
  else
    printf '**SETUP ERROR** · %s\n' "$P11LAB_HEADLINE"
  fi
  if [[ -n "$P11LAB_ARTIFACT_URL" ]]; then
    printf '\n[Full report](%s)\n' "$P11LAB_ARTIFACT_URL"
  fi
} >> "$GITHUB_STEP_SUMMARY"
