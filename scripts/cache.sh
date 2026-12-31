#!/usr/bin/env bash
set -u
. "$GITHUB_ACTION_PATH/scripts/common.sh"

emit_disabled() {
  local reason="$1"
  printf 'baseline-sha=\nsince-sha=\nbaseline-status=%s\nsince-status=%s\nbaseline-path=\nsince-path=\nbaseline-key=\nsince-key=\ncache-root=\ncache-key=\n' \
    "$reason" "$reason" >> "$GITHUB_OUTPUT"
}

checkout_sha=$(git rev-parse --verify HEAD 2>/dev/null || true)
subject_sha="${P11LAB_SHA_OVERRIDE:-${checkout_sha:-${P11LAB_SHA:-${GITHUB_SHA:-unknown}}}}"
variant="${P11LAB_ID:-${GITHUB_JOB:-check}}"
if [[ ! "$subject_sha" =~ ^[0-9a-fA-F]{40,64}$ ]] || ! valid_variant "$variant"; then
  emit_disabled invalid-identity
  exit 0
fi
subject_sha=$(printf '%s' "$subject_sha" | tr '[:upper:]' '[:lower:]')

P11LAB_REFERENCE_CACHE_HIT=false
resolve_reference "${P11LAB_BASELINE:-}" "$subject_sha" "$variant"
baseline_sha="$REFERENCE_SHA"
baseline_status="$REFERENCE_STATUS"
[[ -n "$baseline_sha" ]] && baseline_status=resolved
P11LAB_REFERENCE_CACHE_HIT=false
resolve_reference "${P11LAB_SINCE:-}" "$subject_sha" "$variant"
since_sha="$REFERENCE_SHA"
since_status="$REFERENCE_STATUS"
[[ -n "$since_sha" ]] && since_status=resolved

checker="${P11LAB_CHECKER:-}"
namespace="${P11LAB_CACHE_NAMESPACE:-}"
fingerprint_input="${P11LAB_CACHE_FINGERPRINT:-}"
stable_checker=false
if [[ "$checker" =~ ^pkcs11-check==[0-9]+\.[0-9]+\.[0-9]+([+.-][A-Za-z0-9._-]+)?$ ]]; then
  stable_checker=true
fi
if [[ -z "$fingerprint_input" && "$stable_checker" != true && -z "$namespace" ]]; then
  emit_disabled cache-fingerprint-required
  exit 0
fi
fingerprint=$(printf '%s\0' "${fingerprint_input:-$checker}" "$namespace" \
  "${P11LAB_KAT_KEY:-}" "${P11LAB_MARKER:-}" "${P11LAB_MATCH:-}" \
  "${P11LAB_INTERFACE:-}" "${P11LAB_PROFILE:-}" "${P11LAB_BUILD:-}" | sha256_text)

workflow_ref="${GITHUB_WORKFLOW_REF:-local}"
workflow_ref="${workflow_ref%@*}"
root="${RUNNER_TEMP:?RUNNER_TEMP is not set}/p11lab-check-reports"
key_base="p11lab-check/ci-1/${RUNNER_OS:-unknown}/${RUNNER_ARCH:-unknown}/${workflow_ref}/${fingerprint}/${variant}"
baseline_path=
since_path=
[[ -n "$baseline_sha" ]] && baseline_path="$root/$baseline_sha/$variant"
[[ -n "$since_sha" ]] && since_path="$root/$since_sha/$variant"

printf 'baseline-sha=%s\nsince-sha=%s\nbaseline-status=%s\nsince-status=%s\n' \
  "$baseline_sha" "$since_sha" "$baseline_status" "$since_status" >> "$GITHUB_OUTPUT"
printf 'baseline-path=%s\nsince-path=%s\ncache-root=%s\ncache-key=%s/%s\n' \
  "$baseline_path" "$since_path" "$root" "$key_base" "$subject_sha" >> "$GITHUB_OUTPUT"
if [[ -n "$baseline_sha" ]]; then
  printf 'baseline-key=%s/%s\n' "$key_base" "$baseline_sha" >> "$GITHUB_OUTPUT"
else
  printf 'baseline-key=\n' >> "$GITHUB_OUTPUT"
fi
if [[ -n "$since_sha" ]]; then
  printf 'since-key=%s/%s\n' "$key_base" "$since_sha" >> "$GITHUB_OUTPUT"
else
  printf 'since-key=\n' >> "$GITHUB_OUTPUT"
fi
