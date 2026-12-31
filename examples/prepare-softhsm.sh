#!/usr/bin/env bash
# Caller-owned Linux example. Use a newly created, empty directory.
set +x
set -euo pipefail
umask 077

module=$(realpath -e -- "${1:?module path required}")
root=$(realpath -e -- "${2:?new, empty directory required}")
count=${3:?worker count required}
: "${TEST_PIN:?set TEST_PIN for the disposable tokens}"
if [[ ! -f "$module" || ! -d "$root" || ! "$count" =~ ^[1-9][0-9]?$ ]]; then
  echo 'Expected a module file, new directory and worker count from 1 to 99.' >&2
  exit 2
fi
if [[ "$root" == *[$'\r\n"\\']* ]]; then
  echo 'Choose a temporary directory path without quotes, backslashes or line breaks.' >&2
  exit 2
fi
if [[ -n $(find "$root" -mindepth 1 -maxdepth 1 -print -quit) ]]; then
  echo 'Refusing to initialize tokens outside a new, empty store.' >&2
  exit 2
fi

staged=$(mktemp "$root/workers.XXXXXXXX")
for ((i = 1; i <= count; i++)); do
  worker="$root/w$i"
  store="$worker/tokens"
  mkdir -- "$worker"
  mkdir -- "$store"
  for ((j = 1; j < i; j++)); do
    if [[ "$store" -ef "$root/w$j/tokens" ]]; then
      echo 'Worker stores refer to the same directory.' >&2
      exit 2
    fi
  done
  conf="$worker/softhsm.conf"
  label="p11lab-w$i"
  printf 'directories.tokendir = %s\nobjectstore.backend = file\n' "$store" > "$conf"
  slots=$(SOFTHSM2_CONF="$conf" softhsm2-util --module "$module" --show-slots)
  if [[ $(awk '/Initialized:/ { print $2 }' <<< "$slots") != no ]]; then
    echo "Expected one uninitialized slot in the fresh store for w$i." >&2
    exit 2
  fi
  so_pin=$(openssl rand -hex 12)
  if ! SOFTHSM2_CONF="$conf" softhsm2-util --module "$module" --init-token --free \
      --label "$label" --so-pin "$so_pin" --pin "$TEST_PIN" >/dev/null 2>&1; then
    echo "Could not initialize the fresh store for w$i." >&2
    exit 1
  fi
  unset so_pin
  slots=$(SOFTHSM2_CONF="$conf" softhsm2-util --module "$module" --show-slots)
  if [[ $(awk '/Label:/ { print $2 }' <<< "$slots") != "$label" ]]; then
    echo "The module did not report the prepared token for w$i." >&2
    exit 1
  fi
  printf '[[worker]]\nid = "w%s"\nslot = 0\nenv = { SOFTHSM2_CONF = "%s" }\n\n' \
    "$i" "$conf" >> "$staged"
done
mv -- "$staged" "$root/workers.toml"
printf '%s\n' "$root/workers.toml"
