#!/usr/bin/env bash
set -u
. "$GITHUB_ACTION_PATH/scripts/common.sh"

output_dir=$(new_report_dir p11lab-check-compare)
printf 'artifact-name=pkcs11-check-compare-%s\n' "$(basename "$output_dir")" >> "$GITHUB_OUTPUT"

if [[ -n "$P11LAB_REPORTS" && -n "$P11LAB_ARTIFACTS" ]]; then
  echo "::error::reports and artifacts are mutually exclusive"
  write_error_outputs "$output_dir" selection
  prepare_publish_dir "$output_dir" >/dev/null
  exit 0
fi
if [[ -z "$P11LAB_REPORTS" && -z "$P11LAB_ARTIFACTS" ]]; then
  echo "::error::one of reports or artifacts is required"
  write_error_outputs "$output_dir" selection
  prepare_publish_dir "$output_dir" >/dev/null
  exit 0
fi

checker="${P11LAB_CHECKER:-installed}"
venv=$(new_report_dir p11lab-check-compare-venv)
if ! checker_bin=$(install_checker "$checker" "$venv"); then
  echo "::error::could not install pkcs11-check from the supplied checker specification"
  write_error_outputs "$output_dir" install
  prepare_publish_dir "$output_dir" >/dev/null
  exit 0
fi
if [[ "$checker" == installed ]]; then
  checker_python=0
  checker_report=$(printf '%s\n' "$checker_bin" | sed -n '2p')
else
  checker_python=1
  checker_python_bin=$(printf '%s\n' "$checker_bin" | head -n 1)
fi

args=(compare --output-dir "$output_dir")
if [[ -n "$P11LAB_BASELINE" ]]; then args+=(--baseline "$P11LAB_BASELINE"); fi
if [[ "$P11LAB_REQUIRE_BASELINE" == true ]]; then args+=(--require-baseline); fi
if [[ -n "$P11LAB_FAIL_ON_FINDINGS" ]]; then args+=(--fail-on-findings "$P11LAB_FAIL_ON_FINDINGS"); fi
if [[ -n "$P11LAB_EXPECTED" ]]; then args+=(--expected "$P11LAB_EXPECTED"); fi
jobs_result="$P11LAB_JOBS_RESULT"
if [[ "${P11LAB_DOWNLOAD_OUTCOME:-}" == failure ]]; then jobs_result=artifact-download-failed; fi
if [[ -n "$jobs_result" ]]; then args+=(--jobs-result "$jobs_result"); fi
if [[ -n "$P11LAB_SUMMARY" ]]; then args+=(--summary "$P11LAB_SUMMARY"); fi
args+=(--)

while IFS= read -r report; do
  [[ -n "$report" ]] && args+=("$report")
done <<< "$P11LAB_REPORTS"
if [[ -n "$P11LAB_ARTIFACTS" ]]; then
  for report_dir in "${P11LAB_INPUT_DIR:?P11LAB_INPUT_DIR is not set}"/*; do
    [[ -d "$report_dir" ]] || continue
    args+=("$report_dir")
  done
fi

set +e
if [[ "$checker_python" == 1 ]]; then
  "$checker_python_bin" -m pkcs11_check.report "${args[@]}"
else
  "$checker_report" "${args[@]}"
fi
status=$?
set -e

receipt=$(read_receipt "$output_dir" "$status" 2>/dev/null || true)
if [[ -z "$receipt" ]]; then
  echo "::error::pkcs11-check did not produce a valid ci.json receipt"
  write_error_outputs "$output_dir" receipt
  prepare_publish_dir "$output_dir" >/dev/null
else
  prepare_publish_dir "$output_dir" >/dev/null
  {
    printf 'report-dir=%s\nexit-code=%s\n' "$output_dir" "$status"
    printf '%s\n' "$receipt"
  } >> "$GITHUB_OUTPUT"
fi
exit 0
