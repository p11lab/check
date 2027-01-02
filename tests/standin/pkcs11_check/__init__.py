"""What both commands of the stand-in write, as the contract between checker and action says."""

import json
import os
import signal
import sys

VERSION = "0.5.2"
COUNTS = ("passed", "failed", "crashed", "timeout", "skipped", "xfailed", "error", "total")
CODES = {"pass": 0, "fail": 1, "error": 2}


def record(program, options):
    """Note how the program was called, for the tests. A PIN only as yes or no."""
    path = os.environ.get("STANDIN_CALLS")
    if path:
        call = {
            "program": program,
            "arguments": sys.argv[1:],
            "options": vars(options),
            "folder": os.getcwd(),
            "pin": os.environ.get("P11TEST_PIN"),
            "so_pin": os.environ.get("P11TEST_SO_PIN"),
            "environment": sorted(os.environ),
            "modules": sorted(
                str(m.__file__) for m in sys.modules.values() if getattr(m, "__file__", 0)
            ),
            "safe_path": sys.flags.safe_path,
        }
        with open(path, "a", encoding="utf-8") as calls:
            calls.write(json.dumps(call, default=str) + "\n")


def reference(folder, name, sha, missing):
    """The status of one earlier report, and its words for the heading."""
    label = (name or str(folder or "")) + (f"@{sha[:7]}" if sha else "")
    if missing:
        return "missing", f"NOT COMPARED · {label} · {missing}"
    if folder is None:
        return "none", ""
    try:
        of = json.loads((folder / "ci.json").read_text(encoding="utf-8"))["provenance"]["sha"]
    except (OSError, ValueError, KeyError):
        return "refused", f"NOT COMPARED · {label} · no readable report"
    if sha and of != sha:
        return "refused", f"NOT COMPARED · {label} · the report is of {of[:7]}"
    return "compared", f"against {label}"


def write_report(
    folder, *, result, variant, sha=None, baseline=None, since=None, detail="", finished=True
):
    folder.mkdir(parents=True, exist_ok=True)
    if any(folder.iterdir()):
        sys.exit("the output folder must be empty")
    base, base_words = baseline or ("none", "")
    old, old_words = since or ("none", "")
    interrupted = bool(detail)
    deviations = os.environ.get("STANDIN_DEVIATIONS", "")
    review = bool(deviations) and result == "pass"
    told = f"REVIEW · 100% new: {deviations} deviations" if review else ""
    headline = " - ".join(
        x
        for x in (f"CI {'PASS' if result == 'pass' else 'FAIL'}", told, variant, base, detail)
        if x
    )
    headline = os.environ.get("STANDIN_HEADLINE", headline)
    values = {"result": result, "incomplete": str(interrupted).lower(), "regressions": "0"}
    values |= {"finished": str(finished).lower(), "review": str(review).lower()}
    values |= dict.fromkeys(COUNTS, "1")
    if deviations:
        values |= {"failed": "0", "xfailed": deviations}
    values |= {"baseline-status": base, "since-status": old}
    values |= {"usable-as-baseline": str(result != "error" and not interrupted).lower()}
    values |= {"headline": headline}
    decision = {
        "schema": "pkcs11-check/ci/1",
        "result": result,
        "incomplete": interrupted,
        "regressions": 0,
        "provenance": {"sha": sha, "variant_id": variant},
        "facts": {"variant_id": variant},
        **json.loads(os.environ.get("STANDIN_COMPARISON", "{}")),
    }
    more = os.environ.get("STANDIN_PAGE")
    page = "\n".join(x for x in (f"# {headline}", base_words, old_words, more) if x) + "\n"
    for name, text in {
        "ci.json": json.dumps(decision),
        "outputs.txt": "".join(f"{k}={v}\n" for k, v in values.items()),
        "summary.md": page,
        "page.md": page,
        "log.txt": "output of the phases\n",
    }.items():
        (folder / name).write_bytes(text.encode("utf-8"))
    return CODES[result]


def start():
    """The switches of the tests: Windows line ends, and a signal that ends a run in order."""
    sys.stdout.reconfigure(newline="\r\n" if os.environ.get("STANDIN_CRLF") else None)
    signal.signal(signal.SIGTERM, signal.default_int_handler)
