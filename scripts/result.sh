#!/usr/bin/env bash
# The outputs of the checker become those of the action. No result is an error, never a pass.
. "${BASH_SOURCE%/*}/common.sh"

results="$P11LAB_REPORT_DIR/outputs.txt"

# GitHub gives a cancelled run 10 seconds. That is enough for a short decision of the checker, but
# not always for the page. Here are minutes, and the page can be made from the files of the run.
if grep -qs '^finished=false' "$results"; then
  whole=$(mktemp -d "$RUNNER_TEMP/p11lab-check/whole.XXXXXX")
  arguments=(compare "--output-dir=$whole")
  add_inputs
  add_report baseline "$P11LAB_BASELINE_DIR" "no saved report of this revision"
  add_report since "$P11LAB_SINCE_DIR" "no saved report of this revision"
  "$P11LAB_PROGRAMS/pkcs11-check-report" "${arguments[@]}" "$P11LAB_REPORT_DIR" || true
  if [[ -f "$whole/outputs.txt" ]]; then mv -f -- "$whole"/* "$P11LAB_REPORT_DIR/"; fi
fi

if [[ -f "$results" ]]; then
  tr -d '\r' < "$results" >> "$GITHUB_OUTPUT"
  headline=$(sed -n 's/^headline=//p' "$results")
  if [[ "$P11LAB_REPORT_ONLY" == true ]] && ! grep -Eq '^(result=error|incomplete=true)' "$results"; then
    if ! grep -Eq '^(result=fail|review=true)' "$results"; then exit 0; fi
    headline=$(sed -E 's/^CI (PASS|FAIL)//; s/^ (-|·) REVIEW//; s/^ (-|·) //' <<< "$headline")
    text="Complete. To look at: $headline"
    if [[ "$headline" == *" builds complete"* ]]; then
      text="Complete: ${headline%% builds complete*} builds. See the page of this run"
    fi
    printf '::notice title=PKCS #11::%s\n' "${text//%/%25}"
    exit 0
  fi
  kind=error
  if grep -q '^result=pass' "$results"; then kind=warning; fi
  if [[ "$kind" == error ]] || grep -q '^review=true' "$results"; then
    printf '::%s title=PKCS #11::%s\n' "$kind" "${headline//%/%25}"
  fi
  # The step before has not stopped the job.
  if [[ "$P11LAB_REPORT_ONLY" == true ]]; then exit 1; fi
  exit 0
fi
output result error
output incomplete true
reason="pkcs11-check ended without a result: see the log of its step"
if [[ -z "$P11LAB_ERROR" ]]; then printf '::error title=p11lab/check::%s\n' "$reason"; fi
output headline "${P11LAB_ERROR:-$reason}"
exit 2
