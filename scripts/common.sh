#!/usr/bin/env bash

new_report_dir() {
  local prefix="$1"
  mktemp -d "${RUNNER_TEMP:?RUNNER_TEMP is not set}/${prefix}.XXXXXX"
}

venv_python() {
  local venv="$1"
  if [[ -x "$venv/bin/python" ]]; then
    printf '%s\n' "$venv/bin/python"
  else
    printf '%s\n' "$venv/Scripts/python.exe"
  fi
}

valid_variant() {
  [[ "${1:-}" =~ ^[A-Za-z0-9][A-Za-z0-9._-]{0,62}$ ]]
}

sha256_text() {
  if command -v sha256sum >/dev/null 2>&1; then
    sha256sum | cut -d' ' -f1
  elif command -v shasum >/dev/null 2>&1; then
    shasum -a 256 | cut -d' ' -f1
  else
    git hash-object --stdin
  fi
}

install_checker() {
  local checker="$1" venv="$2"
  if [[ "$checker" == installed ]]; then
    command -v pkcs11-check >/dev/null 2>&1 || return 1
    command -v pkcs11-check-report >/dev/null 2>&1 || return 1
    printf '%s\n' "$(command -v pkcs11-check)" "$(command -v pkcs11-check-report)"
    return 0
  fi
  uv venv --python 3.12 "$venv" >/dev/null 2>&1 || return 1
  local python
  python=$(venv_python "$venv")
  uv pip install --python "$python" -- "$checker" >/dev/null 2>&1 || return 1
  printf '%s\n' "$python"
}

prepare_publish_dir() {
  local report_dir="$1"
  local publish_dir="$report_dir/publish"
  mkdir -p "$publish_dir"
  local name
  for name in ci.json summary.md page.md results.json report.jsonl profile-selection.json \
    case-nodeids.txt; do
    if [[ -f "$report_dir/$name" ]]; then
      cp "$report_dir/$name" "$publish_dir/$name"
    fi
  done
  if [[ -d "$report_dir/profile" ]]; then
    mkdir -p "$publish_dir/profile"
    for name in results.json report.jsonl profile-selection.json case-nodeids.txt; do
      if [[ -f "$report_dir/profile/$name" ]]; then
        cp "$report_dir/profile/$name" "$publish_dir/profile/$name"
      fi
    done
    rmdir "$publish_dir/profile" 2>/dev/null || true
  fi
  printf '%s\n' "$publish_dir"
}

write_error_outputs() {
  local report_dir="$1" detail="$2"
  if [[ ! -e "$report_dir/summary.md" ]]; then
    printf 'p11lab/check adapter error: %s\n' "$detail" > "$report_dir/summary.md"
  fi
  printf 'report-dir=%s\nresult=error\nincomplete=true\nregressions=\nexit-code=2\nerror=%s\n' \
    "$report_dir" "$detail" >> "$GITHUB_OUTPUT"
}

read_receipt() {
  local report_dir="$1" status="$2"
  local receipt="$report_dir/ci.json"
  [[ -f "$receipt" ]] || return 1
  command -v jq >/dev/null 2>&1 || return 1
  jq -e 'type == "object" and (.schema == "pkcs11-check/ci/1") and (.result | type == "string") and (.result == "pass" or .result == "fail" or .result == "error") and (.incomplete | type == "boolean") and (.regressions == null or ((.regressions | type == "number") and (.regressions | isfinite) and (.regressions | floor == .) and (.regressions >= 0)))' "$receipt" >/dev/null 2>&1 || return 1
  local result incomplete regressions
  result=$(jq -r '.result' "$receipt") || return 1
  incomplete=$(jq -r '.incomplete' "$receipt") || return 1
  regressions=$(jq -r 'if .regressions == null then "" else (.regressions | tostring) end' "$receipt") || return 1
  if [[ "$status" == 0 && "$result" != pass ]] ||
    [[ "$status" == 1 && "$result" != fail ]] ||
    [[ "$status" -ge 2 && "$result" != error ]]; then
    return 1
  fi
  printf 'result=%s\nincomplete=%s\nregressions=%s\n' "$result" "$incomplete" "$regressions"
}

resolve_reference() {
  # shellcheck disable=SC2034
  local spec="$1" subject_sha="$2" variant="$3"
  REFERENCE_STATUS=none
  REFERENCE_SHA=
  REFERENCE_PATH=
  [[ -n "$spec" ]] || return 0
  valid_variant "$variant" || { REFERENCE_STATUS=invalid-variant; return 0; }
  if [[ -d "$spec" ]]; then
    REFERENCE_STATUS=provided
    REFERENCE_PATH=$(cd "$spec" && pwd -P)
    return 0
  fi
  local ref
  case "$spec" in
    base)
      if [[ -n "${P11LAB_BASE_SHA:-}" ]]; then
        ref="$P11LAB_BASE_SHA"
      else
        REFERENCE_STATUS=missing-base
        return 0
      fi
      ;;
    branch:*) ref="refs/remotes/origin/${spec#branch:}" ;;
    tag:*)
      local tag_name="${spec#tag:}"
      [[ -n "$tag_name" ]] || { REFERENCE_STATUS=invalid-tag; return 0; }
      ref="refs/tags/$tag_name"
      ;;
    release|release:*)
      local tag candidate_sha alternate alternate_sha release_line="" release_prefix=""
      [[ "$spec" == release:* ]] && release_line="${spec#release:}"
      if [[ -n "$release_line" ]]; then
        if [[ "$release_line" =~ ^([0-9]+)\.([0-9]+)(\.x)?$ ]]; then
          release_prefix="${BASH_REMATCH[1]}.${BASH_REMATCH[2]}"
        else
          REFERENCE_STATUS=invalid-release
          return 0
        fi
      fi
      while IFS=' ' read -r _ tag; do
        [[ "$tag" =~ ^v?[0-9]+\.[0-9]+\.[0-9]+$ ]] || continue
        if [[ -n "$release_prefix" ]]; then
          [[ "${tag#v}" == "$release_prefix".* ]] || continue
        fi
        candidate_sha=$(git rev-parse --verify --end-of-options "refs/tags/$tag^{commit}" 2>/dev/null || true)
        [[ "$candidate_sha" == "$subject_sha" ]] && continue
        if [[ -n "$candidate_sha" && -n "$subject_sha" && "$subject_sha" != unknown ]] &&
          git merge-base --is-ancestor "$candidate_sha" "$subject_sha" 2>/dev/null; then
          alternate="v$tag"
          [[ "$tag" == v* ]] && alternate="${tag#v}"
          alternate_sha=$(git rev-parse --verify --end-of-options "refs/tags/$alternate^{commit}" 2>/dev/null || true)
          if [[ -n "$alternate_sha" && "$alternate_sha" != "$candidate_sha" ]]; then
            REFERENCE_STATUS=ambiguous-release
            return 0
          fi
          ref="refs/tags/$tag"
          break
        fi
      done < <(
        git tag --list '[0-9]*.[0-9]*.[0-9]*' 'v[0-9]*.[0-9]*.[0-9]*' |
          while IFS= read -r tag; do printf '%s %s\n' "${tag#v}" "$tag"; done |
          LC_ALL=C sort -t '.' -k1,1nr -k2,2nr -k3,3nr
      )
      [[ -n "${ref:-}" ]] || { REFERENCE_STATUS=missing-release; return 0; }
      ;;
    *) REFERENCE_STATUS=unresolved; return 0 ;;
  esac
  if [[ "$ref" =~ ^[0-9a-fA-F]{40,64}$ ]]; then
    REFERENCE_SHA=$(printf '%s' "$ref" | tr '[:upper:]' '[:lower:]')
  else
    REFERENCE_SHA=$(git rev-parse --verify --end-of-options "$ref^{commit}" 2>/dev/null || true)
  fi
  if [[ -z "$REFERENCE_SHA" ]]; then
    REFERENCE_STATUS=missing-ref
    return 0
  fi
  [[ "$REFERENCE_SHA" =~ ^[0-9a-f]{40,64}$ ]] || { REFERENCE_STATUS=invalid-sha; return 0; }
  local candidate="${RUNNER_TEMP:?RUNNER_TEMP is not set}/p11lab-check-reports/$REFERENCE_SHA/$variant"
  if [[ "${P11LAB_REFERENCE_CACHE_HIT:-false}" == true ]] &&
    [[ -f "$candidate/ci.json" ]] && validate_trusted_report "$candidate" "$REFERENCE_SHA" "$variant"; then
    # shellcheck disable=SC2034
    REFERENCE_STATUS=compared
    # shellcheck disable=SC2034
    REFERENCE_PATH=$(cd "$candidate" && pwd -P)
    return 0
  fi
  # shellcheck disable=SC2034
  REFERENCE_STATUS=missing-report
}

resolve_frozen_reference() {
  local spec="$1" frozen_sha="$2" frozen_status="$3" variant="$4"
  REFERENCE_STATUS=none
  REFERENCE_SHA=
  REFERENCE_PATH=
  [[ -n "$spec" ]] || return 0
  valid_variant "$variant" || { REFERENCE_STATUS=invalid-variant; return 0; }
  if [[ -d "$spec" ]]; then
    REFERENCE_STATUS=provided
    REFERENCE_PATH=$(cd "$spec" && pwd -P)
    return 0
  fi
  if [[ ! "$frozen_sha" =~ ^[0-9a-fA-F]{40,64}$ ]]; then
    REFERENCE_STATUS="${frozen_status:-missing-ref}"
    return 0
  fi
  REFERENCE_SHA=$(printf '%s' "$frozen_sha" | tr '[:upper:]' '[:lower:]')
  local candidate="${RUNNER_TEMP:?RUNNER_TEMP is not set}/p11lab-check-reports/$REFERENCE_SHA/$variant"
  if [[ "${P11LAB_REFERENCE_CACHE_HIT:-false}" == true ]] &&
    [[ -f "$candidate/ci.json" ]] && validate_trusted_report "$candidate" "$REFERENCE_SHA" "$variant"; then
    REFERENCE_STATUS=compared
    # shellcheck disable=SC2034
    REFERENCE_PATH=$(cd "$candidate" && pwd -P)
    return 0
  fi
  # shellcheck disable=SC2034
  REFERENCE_STATUS=missing-report
}

validate_trusted_report() {
  local report_dir="$1" expected_sha="$2" expected_variant="$3"
  command -v jq >/dev/null 2>&1 || return 1
  jq -e --arg sha "$expected_sha" --arg variant "$expected_variant" \
    '(.schema == "pkcs11-check/ci/1") and (.provenance.sha == $sha) and (.provenance.variant_id == $variant)' \
    "$report_dir/ci.json" >/dev/null 2>&1
}

append_reference_notice() {
  local summary="$1" label="$2" status="$3"
  [[ "$status" == none || "$status" == compared || "$status" == provided ]] && return 0
  printf '\n**%s:** NOT COMPARED · %s\n' "$label" "$status" >> "$summary"
}
