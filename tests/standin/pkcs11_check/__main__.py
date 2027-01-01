"""`pkcs11-check`: version, fetch-data and ci."""

import argparse
import json
import os
import sys
import time
from pathlib import Path

from pkcs11_check import VERSION, record, reference, start, write_report

SOURCES = ("acvp", "cctv", "wycheproof")
CHOICES = ("auto", "true", "false")


def names(text):
    chosen = text.replace(",", " ").split()
    return sorted(SOURCES if "all" in chosen else set(chosen))


def fetch_parser(commands):
    fetch = commands.add_parser("fetch-data", allow_abbrev=False)
    fetch.add_argument("source", nargs="?", default="all")
    fetch.add_argument("--snapshot-key", action="store_true")
    fetch.add_argument("--verify-snapshot", action="store_true")
    fetch.add_argument("--data-dir", type=Path)


def ci_parser(commands):
    ci = commands.add_parser("ci", allow_abbrev=False)
    for name in ("module", "output-dir"):
        ci.add_argument(f"--{name}", type=Path, required=True)
    for name in ("worker-config", "data-dir", "known-failures", "baseline", "since"):
        ci.add_argument(f"--{name}", type=Path)
    for name in ("slot", "workers", "timeout"):
        ci.add_argument(f"--{name}", type=int)
    ci.add_argument("--time-factor", type=float)
    texts = "uri marker match interface fetch-data sha ref-kind crypto-backend backend-family build"
    for name in texts.split():
        ci.add_argument(f"--{name}")
    for kind in ("baseline", "since"):
        for name in ("name", "sha", "missing"):
            ci.add_argument(f"--{kind}-{name}")
    for name in ("require-baseline", "destructive", "skip-slow", "known-failures-starter"):
        ci.add_argument(f"--{name}", action="store_true")
    ci.add_argument("--id", default="default")
    ci.add_argument("--profile", choices=("off", "full"), default="off")
    ci.add_argument("--fail-on-findings", choices=CHOICES, default="auto")
    ci.add_argument("--summary", choices=("folded", "full", "false"), default="folded")


def fetch_data(options):
    chosen = names(options.source)
    if options.snapshot_key:
        print("standin-data-" + "-".join(chosen))
        return 0
    there = sorted(p.name for p in options.data_dir.iterdir()) if options.data_dir.is_dir() else []
    good = there == chosen and all((options.data_dir / n / "good").is_file() for n in chosen)
    print(json.dumps({"status": "verified" if good else "miss"}))
    return 0 if good else 1


def ci(options):
    fetched = []
    if options.fetch_data:
        for name in names(options.fetch_data):
            folder = options.data_dir / name
            if not folder.is_dir():  # a quick look, as the checker takes it
                folder.mkdir(parents=True)
                (folder / "good").touch()
                fetched.append(name)
    print("fetched:", *fetched)
    detail = ""
    try:
        print("running tests", flush=True)
        time.sleep(float(os.environ.get("STANDIN_SECONDS", "0")))
    except KeyboardInterrupt:
        detail = "interrupted"
    if os.environ.get("STANDIN_DIES"):
        os._exit(3)
    kinds = {
        kind: reference(
            *(getattr(options, kind + part) for part in ("", "_name", "_sha", "_missing"))
        )
        for kind in ("baseline", "since")
    }
    result = os.environ.get("STANDIN_RESULT", "pass")
    if detail or (options.require_baseline and kinds["baseline"][0] != "compared"):
        result = "fail"
    killed = detail and os.environ.get("STANDIN_KILLED")  # before its whole report was made
    code = write_report(
        options.output_dir,
        result=result,
        variant=options.id,
        sha=options.sha,
        detail=detail,
        finished=not killed,
        **kinds,
    )
    if result != "error":
        (options.output_dir / "results.json").write_text("{}", encoding="utf-8")
        (options.output_dir / "report.jsonl").write_text("{}\n", encoding="utf-8")
    if killed:
        os._exit(1)
    if options.known_failures_starter:
        (options.output_dir / "known-failures.toml").touch()
    if options.profile == "full":
        (options.output_dir / "profile").mkdir()
        (options.output_dir / "profile" / "results.json").write_text("{}", encoding="utf-8")
    return code


def main():
    start()
    parser = argparse.ArgumentParser(prog="pkcs11-check", allow_abbrev=False)
    version = os.environ.get("STANDIN_VERSION", VERSION)
    parser.add_argument("--version", action="version", version=f"pkcs11-check {version}")
    commands = parser.add_subparsers(dest="command", required=True)
    fetch_parser(commands)
    if not os.environ.get("STANDIN_OLD"):
        ci_parser(commands)
    options = parser.parse_args()
    record("pkcs11-check", options)
    return ci(options) if options.command == "ci" else fetch_data(options)


if __name__ == "__main__":
    sys.exit(main())
