"""`pkcs11-check-report compare`: peers, a baseline for the decision, and one for reading."""

import argparse
import json
import sys
from pathlib import Path

from pkcs11_check import record, reference, start, write_report


def main():
    start()
    parser = argparse.ArgumentParser(prog="pkcs11-check-report", allow_abbrev=False)
    commands = parser.add_subparsers(dest="command", required=True)
    compare = commands.add_parser("compare", allow_abbrev=False)
    compare.add_argument("reports", nargs="*", type=Path)
    compare.add_argument("--output-dir", type=Path, required=True)
    for name in ("baseline", "since", "known-failures"):
        compare.add_argument(f"--{name}", type=Path)
    for kind in ("baseline", "since"):
        for name in ("name", "sha", "missing"):
            compare.add_argument(f"--{kind}-{name}")
    compare.add_argument("--expected", type=json.loads)
    compare.add_argument("--jobs-result")
    compare.add_argument("--require-baseline", action="store_true")
    compare.add_argument("--fail-on-findings", choices=("auto", "true", "false"), default="auto")
    compare.add_argument("--summary", choices=("folded", "full", "false"), default="folded")
    options = parser.parse_args()
    record("pkcs11-check-report", options)

    found, problems = [], []
    for folder in options.reports:
        try:
            decision = json.loads((folder / "ci.json").read_text(encoding="utf-8"))
            found.append(decision["provenance"]["variant_id"])
            problems += [found[-1]] * (decision["result"] != "pass")
        except (OSError, ValueError, KeyError):
            problems.append(f"{folder.name}: no report")
    if options.expected is not None and sorted(options.expected) != sorted(found):
        problems.append(f"expected {sorted(options.expected)}, found {sorted(found)}")
    if options.jobs_result not in (None, "success"):
        problems.append(f"jobs: {options.jobs_result}")
    kinds = {
        kind: reference(
            *(getattr(options, kind + part) for part in ("", "_name", "_sha", "_missing"))
        )
        for kind in ("baseline", "since")
    }
    print("compared", *found, *problems)
    return write_report(
        options.output_dir,
        result="fail" if problems else "pass",
        variant=" ".join(sorted(found)),
        **kinds,
    )


if __name__ == "__main__":
    sys.exit(main())
