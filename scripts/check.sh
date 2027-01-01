#!/usr/bin/env bash
# The checker takes the place of this shell: the runner signals only the first process of a
# step, and a cancelled run can still write its report.
# shellcheck source=scripts/common.sh
. "$(dirname -- "${BASH_SOURCE[0]}")/common.sh"

if [[ -n "$P11LAB_PIN" ]]; then export P11TEST_PIN="$P11LAB_PIN"; fi
if [[ -n "$P11LAB_SO_PIN" ]]; then export P11TEST_SO_PIN="$P11LAB_SO_PIN"; fi
unset P11LAB_PIN P11LAB_SO_PIN

arguments=(ci --known-failures-starter)
add_inputs
add_report baseline "$P11LAB_BASELINE_DIR" "no saved report of this revision"
add_report since "$P11LAB_SINCE_DIR" "no saved report of this revision"
exec "$P11LAB_PROGRAMS/pkcs11-check" "${arguments[@]}"
