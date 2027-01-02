# shellcheck shell=bash
# Read by the other scripts. Bash 3.2 has to be enough: macOS has no newer one.
set -euo pipefail

# The modules of the checker come from its own environment, never from the checkout.
export PYTHONSAFEPATH=1
if [[ "${P11LAB_CHECKER:-}" != installed ]]; then unset PYTHONPATH PYTHONHOME; fi

# A container job reads the checkout of another user. Before 2.38, git takes the permission for
# that only from a file, and before 2.32 only from one in HOME.
git() {
  local home="${RUNNER_TEMP:?}/p11lab-check/git"
  mkdir -p "$home"
  printf '[safe]\n\tdirectory = *\n' > "$home/.gitconfig"
  HOME=$home GIT_CONFIG_GLOBAL=$home/.gitconfig command git "$@"
}

output() { printf '%s=%s\n' "$1" "${2//[$'\r\n']/ }" >> "$GITHUB_OUTPUT"; }

# The step "Result" passes the reason on to the outputs and to the job summary.
fail() {
  printf '::error title=p11lab/check::%s\n' "${1//%/%25}"
  output error "$1"
  exit 2
}

# slug TEXT: only characters that an id, a path and an artifact name can have.
slug() {
  printf '%s' "$1" | LC_ALL=C tr -cs 'A-Za-z0-9.' '-' | sed 's/^[-.]*//; s/[-.]*$//'
}

# short_hash TEXT...
short_hash() {
  printf '%s\0' "$@" | { sha256sum 2> /dev/null || shasum -a 256; } | cut -c 1-16
}

# add_inputs: each P11LAB_OPT_TIME_FACTOR=2 becomes --time-factor=2 in `arguments`, and each
# P11LAB_FLAG_SKIP_SLOW=true becomes --skip-slow.
add_inputs() {
  local variable value name
  for variable in "${!P11LAB_OPT_@}" "${!P11LAB_FLAG_@}"; do
    value=${!variable}
    name=$(tr 'A-Z_' 'a-z-' <<< "${variable#P11LAB_*_}")
    case "$variable=$value" in
      P11LAB_OPT_*=) ;;
      P11LAB_OPT_*) arguments+=("--$name=$value") ;;
      *=true) arguments+=("--$name") ;;
      *=false) ;;
      *) fail "$name must be true or false, not '$value'" ;;
    esac
  done
}

# A run that only reports has no opinion about a baseline, so the two together are a mistake.
check_report_only() {
  case "$P11LAB_REPORT_ONLY" in
    false) ;;
    true)
      if [[ "$P11LAB_FLAG_REQUIRE_BASELINE" == true ]]; then
        fail "report-only and require-baseline cannot both be true"
      fi
      ;;
    *) fail "report-only must be true or false, not '$P11LAB_REPORT_ONLY'" ;;
  esac
}

# add_report KIND FOLDER REASON: an earlier report, or why it is not there.
add_report() {
  if [[ -z "$2" ]]; then
    return
  elif [[ -e "$2" ]]; then
    arguments+=("--$1=$2")
  else
    arguments+=("--$1-missing=$3")
  fi
}
