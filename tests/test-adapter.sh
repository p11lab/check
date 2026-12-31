#!/usr/bin/env bash
set -euo pipefail

GITHUB_ACTION_PATH=$(cd -- "$(dirname -- "$0")/.." && pwd -P)
RUNNER_TEMP=$(mktemp -d)
export GITHUB_ACTION_PATH RUNNER_TEMP
trap 'rm -rf -- "$RUNNER_TEMP"' EXIT
export GITHUB_OUTPUT="$RUNNER_TEMP/results"
export PATH="$RUNNER_TEMP/bin:$PATH"
mkdir "$RUNNER_TEMP/bin" "$RUNNER_TEMP/inputs"

cat > "$RUNNER_TEMP/bin/pkcs11-check" <<'STUB'
#!/usr/bin/env bash
set -euo pipefail
if [[ "$1" == fetch-data ]]; then
  [[ ! -v P11TEST_PIN ]]
  if [[ "$2" == --snapshot-key ]]; then
    printf '%s\n' '{"status":"lookup","cache_key":"fixture-kat-key"}'
    exit 0
  fi
  [[ "$2" == --verify-snapshot && "$3" == --data-dir && -f "$4/verified" ]]
  exit
fi
[[ ${P11TEST_PIN:-} == fixture-pin && ! -v P11LAB_PIN ]]
data_dir=
fetch=false
while [[ $# -gt 0 ]]; do
  case "$1" in
    --output-dir) output="$2"; shift ;;
    --module) [[ "$2" == 'module with spaces.so' ]]; shift ;;
    --data-dir) data_dir="$2"; shift ;;
    --fetch-data) fetch=true; shift ;;
  esac
  shift
done
if [[ "$fetch" == true && -n "$data_dir" ]]; then
  [[ "${STUB_REFUSE_FETCH:-}" != true ]]
  touch "$data_dir/verified"
fi
if [[ ${STUB_MISSING_RECEIPT:-} == true ]]; then
  printf 'Partial evidence\n' > "$output/report.jsonl"
  exit 0
fi
printf '%s\n' '{"schema":"pkcs11-check/ci/1","result":"pass","incomplete":false,"regressions":0}' > "$output/ci.json"
printf 'CI PASS\n' > "$output/summary.md"
mkdir "$output/profile"
for name in report.jsonl results.json profile-selection.json case-nodeids.txt private-receipt.json; do
  printf 'fixture\n' > "$output/profile/$name"
done
STUB

cat > "$RUNNER_TEMP/bin/pkcs11-check-report" <<'STUB'
#!/usr/bin/env bash
set -euo pipefail
count=0
while [[ $# -gt 0 ]]; do
  case "$1" in
    --output-dir) output="$2"; shift ;;
    --) shift; break ;;
  esac
  shift
done
for dir; do [[ -d "$dir" ]]; count=$((count + 1)); done
[[ "$count" -eq 5 ]]
printf '%s\n' '{"schema":"pkcs11-check/ci/1","result":"fail","incomplete":true,"regressions":null}' > "$output/ci.json"
exit 1
STUB
chmod +x "$RUNNER_TEMP/bin/"*

export P11LAB_CHECKER=installed P11LAB_MODULE='module with spaces.so' P11LAB_PIN=fixture-pin
export P11LAB_ID=variant P11LAB_SLOT='' P11LAB_URI='' P11LAB_WORKER_CONFIG='' P11LAB_WORKERS=''
export P11LAB_PROFILE=off P11LAB_MARKER='' P11LAB_MATCH='' P11LAB_INTERFACE='' P11LAB_FETCH_DATA=''
export P11LAB_KNOWN_FAILURES='' P11LAB_BASELINE='' P11LAB_SINCE='' P11LAB_REQUIRE_BASELINE=false
export P11LAB_FAIL_ON_FINDINGS=auto P11LAB_SUMMARY=folded

bash "$GITHUB_ACTION_PATH/scripts/run-ci.sh"
first=$(sed -n 's/^report-dir=//p' "$GITHUB_OUTPUT")
grep -Fxq 'incomplete=false' "$GITHUB_OUTPUT"
grep -Fxq 'regressions=0' "$GITHUB_OUTPUT"
[[ -f "$first/publish/ci.json" ]]
[[ -f "$first/publish/profile/profile-selection.json" ]]
[[ -f "$first/publish/profile/report.jsonl" ]]
[[ ! -e "$first/publish/profile/private-receipt.json" ]]
: > "$GITHUB_OUTPUT"
STUB_MISSING_RECEIPT=true bash "$GITHUB_ACTION_PATH/scripts/run-ci.sh"
second=$(sed -n 's/^report-dir=//p' "$GITHUB_OUTPUT")
[[ "$first" != "$second" && -f "$second/publish/report.jsonl" ]]
grep -Fxq 'result=error' "$GITHUB_OUTPUT"

export P11LAB_REPORTS='' P11LAB_ARTIFACTS='pkcs11-*' P11LAB_INPUT_DIR="$RUNNER_TEMP/inputs"
export P11LAB_EXPECTED='["one","two","three","four","five"]' P11LAB_JOBS_RESULT=failure
for name in one two three four five; do mkdir "$P11LAB_INPUT_DIR/pkcs11-$name"; done
: > "$GITHUB_OUTPUT"
bash "$GITHUB_ACTION_PATH/scripts/compare.sh"
grep -Fxq 'result=fail' "$GITHUB_OUTPUT"
grep -Fxq 'exit-code=1' "$GITHUB_OUTPUT"
grep -Fxq 'incomplete=true' "$GITHUB_OUTPUT"

: > "$GITHUB_OUTPUT"
env -u P11LAB_PIN bash "$GITHUB_ACTION_PATH/scripts/kat.sh"
export P11LAB_KAT_DIR P11LAB_PREPARED_CHECKER
P11LAB_KAT_DIR=$(sed -n 's/^kat-dir=//p' "$GITHUB_OUTPUT")
P11LAB_PREPARED_CHECKER=$(sed -n 's/^checker-bin=//p' "$GITHUB_OUTPUT")
export P11LAB_FETCH_DATA=all
: > "$GITHUB_OUTPUT"
bash "$GITHUB_ACTION_PATH/scripts/run-ci.sh"
grep -Fxq 'exit-code=0' "$GITHUB_OUTPUT"
[[ -f "$P11LAB_KAT_DIR/verified" ]]
grep -Fxq "kat-save-dir=$P11LAB_KAT_DIR" "$GITHUB_OUTPUT"

: > "$GITHUB_OUTPUT"
P11LAB_KAT_HIT=true STUB_REFUSE_FETCH=true bash "$GITHUB_ACTION_PATH/scripts/run-ci.sh"
grep -Fxq 'exit-code=0' "$GITHUB_OUTPUT"
if grep -q '^kat-save-dir=' "$GITHUB_OUTPUT"; then
  echo 'A restored KAT snapshot should not be saved again.' >&2
  exit 1
fi

(
  # shellcheck source=scripts/common.sh
  . "$GITHUB_ACTION_PATH/scripts/common.sh"
  git init -q "$RUNNER_TEMP/refs"
  cd "$RUNNER_TEMP/refs"
  git -c user.email=fixture@example.invalid -c user.name=Fixture commit -qm first --allow-empty
  first_sha=$(git rev-parse HEAD)
  git tag 2.7.0
  git tag v2.6.1
  git -c user.email=fixture@example.invalid -c user.name=Fixture commit -qm second --allow-empty
  resolve_reference release "$(git rev-parse HEAD)" variant
  [[ "$REFERENCE_SHA" == "$first_sha" ]]
  git tag v2.7.0
  git -c user.email=fixture@example.invalid -c user.name=Fixture commit -qm third --allow-empty
  resolve_reference release "$(git rev-parse HEAD)" variant
  [[ "$REFERENCE_STATUS" == ambiguous-release ]]
)

printf 'Adapter checks passed.\n'
