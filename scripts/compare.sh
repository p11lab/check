#!/usr/bin/env bash
# Compare saved reports: folders, or the downloaded artifacts of this run.
. "${BASH_SOURCE%/*}/common.sh"

if [[ -n "$P11LAB_REPORTS" && -n "$P11LAB_ARTIFACTS" || -z "$P11LAB_REPORTS$P11LAB_ARTIFACTS" ]]; then
  fail "set reports or artifacts, one of them"
fi

check_report_only
arguments=(compare)
add_inputs
add_folder() {
  if [[ -n "$2" ]]; then arguments+=("--$1-name=${2#./}"); fi
  add_report "$1" "$2" "there is no folder $2"
}
add_folder baseline "$P11LAB_BASELINE"
add_folder since "$P11LAB_SINCE"
arguments+=(--)
options=${#arguments[@]}

while read -r report; do
  report=${report%$'\r'}
  if [[ -n "$report" ]]; then arguments+=("$report"); fi
done <<< "$P11LAB_REPORTS"

# A single artifact is unpacked without a folder of its own. A report that is not complete goes to
# the checker too, which says so. A comparison of an earlier attempt is no build: the step
# "Result" has marked it.
downloads=("$P11LAB_DOWNLOADS"/*/)
for file in "$P11LAB_DOWNLOADS"/*; do
  if [[ -f "$file" ]]; then downloads=("$P11LAB_DOWNLOADS"); fi
done
for report in "${downloads[@]}"; do
  if [[ -d "$report" && ! -e "$report/comparison.txt" ]]; then arguments+=("${report%/}"); fi
done
((${#arguments[@]} > options)) || fail "no artifact of this run matches $P11LAB_ARTIFACTS"

run_checker "$P11LAB_PROGRAMS/pkcs11-check-report" "${arguments[@]}"
