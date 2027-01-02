#!/usr/bin/env bash
# Show several builds side by side. If that is not possible, the summary of the checker stays.
. "${BASH_SOURCE%/*}/common.sh"

# The Python of the checker is next to its programs. That of uv has a folder of its own.
home=$(dirname -- "$P11LAB_PROGRAMS")
for python in "$home/pkcs11-check/bin/python" "$home/pkcs11-check/Scripts/python.exe" \
  "$P11LAB_PROGRAMS/python" "$P11LAB_PROGRAMS/python.exe" python3 python; do
  if command -v "$python" > /dev/null; then break; fi
done
"$python" -X utf8 -I "${BASH_SOURCE%/*}/page.py" ||
  echo "::warning title=p11lab/check::could not make the page with the builds side by side"
