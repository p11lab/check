#!/usr/bin/env bash
set -u
. "$GITHUB_ACTION_PATH/scripts/common.sh"
pin="${P11LAB_PIN:-}"
unset P11LAB_PIN

output_dir=$(new_report_dir p11lab-check)
printf 'artifact-name=pkcs11-check-%s\n' "$(basename "$output_dir")" >> "$GITHUB_OUTPUT"

checkout_sha=$(git rev-parse --verify HEAD 2>/dev/null || true)
subject_sha="${P11LAB_SHA_OVERRIDE:-${checkout_sha:-${P11LAB_SHA:-${GITHUB_SHA:-unknown}}}}"
variant_id="${P11LAB_ID:-${GITHUB_JOB:-check}}"
if [[ "$subject_sha" =~ ^[0-9a-fA-F]{40,64}$ ]]; then
  subject_sha=$(printf '%s' "$subject_sha" | tr '[:upper:]' '[:lower:]')
fi
P11LAB_REFERENCE_CACHE_HIT="${P11LAB_BASELINE_CACHE_HIT:-false}"
resolve_frozen_reference "${P11LAB_BASELINE:-}" "${P11LAB_BASELINE_SHA:-}" \
  "${P11LAB_BASELINE_STATUS:-}" "$variant_id"
baseline_status="$REFERENCE_STATUS"
baseline_arg="$REFERENCE_PATH"
P11LAB_REFERENCE_CACHE_HIT="${P11LAB_SINCE_CACHE_HIT:-false}"
resolve_frozen_reference "${P11LAB_SINCE:-}" "${P11LAB_SINCE_SHA:-}" \
  "${P11LAB_SINCE_STATUS:-}" "$variant_id"
since_status="$REFERENCE_STATUS"
since_arg="$REFERENCE_PATH"
ref_kind="${P11LAB_REF_KIND:-}"
if [[ -z "$ref_kind" ]]; then
  if [[ "${P11LAB_EVENT_NAME:-}" == pull_request && -n "${P11LAB_HEAD_SHA:-}" && "$subject_sha" == "$P11LAB_HEAD_SHA" ]]; then
    ref_kind='head'
  elif [[ "${P11LAB_EVENT_NAME:-}" == pull_request ]]; then
    ref_kind='merge'
  else
    ref_kind='head'
  fi
fi
args=(ci --module "$P11LAB_MODULE" --output-dir "$output_dir")
append_value() {
  local option="$1" value="$2"
  if [[ -n "$value" ]]; then
    args+=("$option" "$value")
  fi
}

append_value --slot "$P11LAB_SLOT"
append_value --uri "$P11LAB_URI"
append_value --worker-config "$P11LAB_WORKER_CONFIG"
append_value --workers "$P11LAB_WORKERS"
append_value --profile "$P11LAB_PROFILE"
append_value --marker "$P11LAB_MARKER"
append_value --match "$P11LAB_MATCH"
append_value --interface "$P11LAB_INTERFACE"
append_value --known-failures "$P11LAB_KNOWN_FAILURES"
append_value --baseline "$baseline_arg"
append_value --since "$since_arg"
append_value --fail-on-findings "$P11LAB_FAIL_ON_FINDINGS"
append_value --summary "$P11LAB_SUMMARY"
append_value --id "${P11LAB_ID:-${GITHUB_JOB:-check}}"
append_value --sha "$subject_sha"
append_value --ref-kind "$ref_kind"
append_value --crypto-backend "${P11LAB_CRYPTO_BACKEND:-}"
append_value --backend-family "${P11LAB_BACKEND_FAMILY:-}"
append_value --build "${P11LAB_BUILD:-}"
if [[ ! "$variant_id" =~ ^[A-Za-z0-9][A-Za-z0-9._-]{0,62}$ ]]; then
  echo "::error::id must start with an alphanumeric character and be at most 63 characters"
  write_error_outputs "$output_dir" invalid-id
  prepare_publish_dir "$output_dir" >/dev/null
  exit 0
fi
if [[ "$P11LAB_REQUIRE_BASELINE" == true ]]; then
  args+=(--require-baseline)
fi

checker="${P11LAB_CHECKER:-installed}"
checker_bin="${P11LAB_PREPARED_CHECKER:-}"
if [[ ! -x "$checker_bin" ]] && ! checker_bin=$(install_checker "$checker" "$(new_report_dir p11lab-check-venv)"); then
  echo "::error::could not install pkcs11-check from the supplied checker specification"
  write_error_outputs "$output_dir" install
  prepare_publish_dir "$output_dir" >/dev/null
  printf 'reference=%s/%s\n' "$baseline_status" "$since_status" >> "$GITHUB_OUTPUT"
  exit 0
fi
checker_cmd=("$(printf '%s\n' "$checker_bin" | sed -n '1p')")
if [[ "$checker" != installed ]]; then
  checker_cmd+=(-m pkcs11_check)
fi

fetch_data="${P11LAB_FETCH_DATA:-}"
data_dir="${P11LAB_DATA_DIR:-}"
kat_dir="${P11LAB_KAT_DIR:-}"
acquired_dir=''
if [[ "$fetch_data" == all && -z "$data_dir" && -n "$kat_dir" ]]; then
  if [[ "${P11LAB_KAT_HIT:-false}" == true ]] &&
    "${checker_cmd[@]}" fetch-data --verify-snapshot --data-dir "$kat_dir" all >/dev/null; then
    fetch_data=''
    data_dir="$kat_dir"
  else
    acquired_dir=$(new_report_dir p11lab-kat-acquire)
    data_dir="$acquired_dir"
  fi
fi
append_value --fetch-data "$fetch_data"
append_value --data-dir "$data_dir"

set +e
P11TEST_PIN="$pin" "${checker_cmd[@]}" "${args[@]}"
status=$?
set -e

if [[ -n "$acquired_dir" && -n "$kat_dir" && ! -e "$kat_dir" ]] &&
  "${checker_cmd[@]}" fetch-data --verify-snapshot --data-dir "$acquired_dir" all >/dev/null &&
  mkdir -p -- "$(dirname -- "$kat_dir")" && mv -- "$acquired_dir" "$kat_dir"; then
  printf 'kat-save-dir=%s\n' "$kat_dir" >> "$GITHUB_OUTPUT"
fi

receipt=$(read_receipt "$output_dir" "$status" 2>/dev/null || true)
if [[ -z "$receipt" ]]; then
  echo "::error::pkcs11-check did not produce a valid ci.json receipt"
  append_reference_notice "$output_dir/summary.md" baseline "$baseline_status"
  append_reference_notice "$output_dir/summary.md" since "$since_status"
  write_error_outputs "$output_dir" receipt
  prepare_publish_dir "$output_dir" >/dev/null
  printf 'reference=%s/%s\n' "$baseline_status" "$since_status" >> "$GITHUB_OUTPUT"
else
  append_reference_notice "$output_dir/summary.md" baseline "$baseline_status"
  append_reference_notice "$output_dir/summary.md" since "$since_status"
  printf 'reference=%s/%s\n' "$baseline_status" "$since_status" >> "$GITHUB_OUTPUT"
  publish_dir=$(prepare_publish_dir "$output_dir")
  if [[ "${P11LAB_CACHE_BASELINE:-false}" == true &&
    ("${P11LAB_EVENT_NAME:-}" == push || "${P11LAB_EVENT_NAME:-}" == release) &&
    "$(printf '%s\n' "$receipt" | sed -n 's/^incomplete=//p')" == false &&
    "$(printf '%s\n' "$receipt" | sed -n 's/^result=//p')" != error ]]; then
    if [[ -n "${P11LAB_CACHE_ROOT:-}" && -n "${P11LAB_CACHE_KEY:-}" ]] &&
      validate_trusted_report "$output_dir" "$subject_sha" "$variant_id"; then
      cache_dir="$P11LAB_CACHE_ROOT/$subject_sha/$variant_id"
      mkdir -p "$cache_dir"
      cp -a "$publish_dir"/. "$cache_dir"/
      printf 'cache-root=%s\ncache-key=%s\n' "$cache_dir" "$P11LAB_CACHE_KEY" >> "$GITHUB_OUTPUT"
    fi
  fi
  {
    printf 'report-dir=%s\nexit-code=%s\n' "$output_dir" "$status"
    printf '%s\n' "$receipt"
  } >> "$GITHUB_OUTPUT"
fi
exit 0
