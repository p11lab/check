#!/usr/bin/env bash
# prepare-softhsm.sh MODULE COUNT: make COUNT SoftHSM2 tokens, each in a store of its own, and
# print the path of a worker list for them. TEST_PIN has the user PIN. Copy it into your project.
set -euo pipefail
umask 077

module=$(realpath -- "${1:?path of the module}")
count=${2:?number of tokens}
: "${TEST_PIN:?user PIN for the new tokens}"

# A new folder, so that no existing token can be hit.
root=$(mktemp -d "${RUNNER_TEMP:-/tmp}/tokens.XXXXXXXX")

# util CONF OPTIONS...: softhsm2-util with one store and the module that is tested.
util() { SOFTHSM2_CONF=$1 softhsm2-util --module "$module" "${@:2}"; }

for ((i = 1; i <= count; i++)); do
  conf="$root/w$i/softhsm2.conf"
  mkdir -p "$root/w$i/tokens"
  printf 'directories.tokendir = %s\nobjectstore.backend = file\n' "$root/w$i/tokens" > "$conf"
  if [[ "$(util "$conf" --show-slots)" =~ Initialized:\ *yes ]]; then
    echo "The module does not use the new store $root/w$i: nothing was changed." >&2
    exit 1
  fi
  util "$conf" --init-token --free --label "test-w$i" --pin "$TEST_PIN" \
    --so-pin "$(od -An -N8 -tx1 /dev/urandom | tr -d ' ')" > /dev/null
  if ! [[ "$(util "$conf" --show-slots)" =~ Label:\ *test-w$i ]]; then
    echo "The module does not see the new token in $root/w$i." >&2
    exit 1
  fi
  printf '[[worker]]\nid = "w%s"\nslot = 0\nenv = { SOFTHSM2_CONF = "%s" }\n\n' "$i" "$conf" \
    >> "$root/workers.toml"
done
echo "$root/workers.toml"
