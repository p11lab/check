#!/usr/bin/env bash
# Install pkcs11-check outside the checkout and see what it can do.
. "${BASH_SOURCE%/*}/common.sh"

if [[ "$P11LAB_CHECKER" == installed ]]; then
  program=$(command -v pkcs11-check) ||
    fail "checker is 'installed', but there is no pkcs11-check on PATH"
  programs=$(dirname -- "$program")
else
  mkdir -p "$RUNNER_TEMP/p11lab-check"
  home=$(mktemp -d "$RUNNER_TEMP/p11lab-check/checker.XXXXXX")
  programs="$home/bin"
  echo "::group::Install $P11LAB_CHECKER"
  # The Python of uv has its OpenSSL inside. That of the system loads libcrypto.so.3, and then a
  # module with an OpenSSL of its own gets this one.
  PATH="$programs:$PATH" UV_TOOL_DIR="$home" UV_TOOL_BIN_DIR="$programs" \
    uv tool install --no-config --managed-python --python 3.12 "$P11LAB_CHECKER" ||
    fail "could not install $P11LAB_CHECKER: see the log of this step"
  echo "::endgroup::"
fi

version=$("$programs/pkcs11-check" --version | tr -d '\r')
version=${version##* }
"$programs/pkcs11-check" ci --help > /dev/null 2>&1 ||
  fail "pkcs11-check $version has no command \`ci\`: this action needs 0.5.2 or newer"
echo "pkcs11-check $version"
output programs "$programs"
output version "$version"

# The key names the pinned versions of the vectors. Without one they are only not cached.
if [[ -n "${P11LAB_SOURCES:-}" ]]; then
  key=$("$programs/pkcs11-check" fetch-data --snapshot-key "$P11LAB_SOURCES" | tr -d '\r') || key=
  output vectors-key "$key"
fi
