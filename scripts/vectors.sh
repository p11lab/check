#!/usr/bin/env bash
# Test vectors out of the cache are used only if the checker finds them complete and unchanged.
# shellcheck source=scripts/common.sh
. "$(dirname -- "${BASH_SOURCE[0]}")/common.sh"

"$P11LAB_PROGRAMS/pkcs11-check" fetch-data --verify-snapshot --data-dir "$P11LAB_VECTORS_DIR" \
  "$P11LAB_SOURCES" || rm -rf -- "${P11LAB_VECTORS_DIR:?}"
