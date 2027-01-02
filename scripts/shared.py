"""What the pages of one build and of several builds have in common."""

from __future__ import annotations

import json
import re

SIGNS = {
    "passed": "✅",
    "failed": "❌",
    "crashed": "💥",
    "timeout": "⏱️",
    "error": "❗",
    "xfailed": "⚠️",
    "skipped": "– not run",
    "not run": "– not run",
    "not offered": "– not offered",
}
PROBLEMS = ("crashed", "timeout", "failed", "error", "xfailed")
#: The lines of the first table. The last ones are only there if a build has one.
NUMBERS = {
    "✅ passed": "passed",
    "❌ failed": "failed",
    "💥 crashed": "crashed",
    "⚠️ deviations": "xfailed",
    "– not run": "skipped",
    "⏱️ no answer in time": "timeout",
    "❗ error": "error",
}
ALWAYS = ("passed", "failed", "crashed", "xfailed", "skipped")
NO_FAMILY = "Not about one mechanism"
#: How many rows, names and letters there are at most. All of them are in ci.json.
ROWS, NAMES, LETTERS = 60, 4, 180

_CODES = re.compile(r"\['(CKR_\w+(?:', 'CKR_\w+)*)'\]")
_NAME = re.compile(r"\b(C(?:K[A-Z])?_\w+)")
#: "[ecdsa_secp160k1_sha256_test.json:tc1-valid]" and "SigVer-SHA2-256-tc102:" are no reason.
_VECTOR = re.compile(r"[\[(]?[\w.:/-]*(?:\.json\b|\btc\d+)[\w.:/-]*[\])]?:?")

# Words


def plain(text):
    """Text of a module is only text: no HTML, no Markdown and no mention."""
    return escaped(" ".join(str(text).split()))


def escaped(line):
    line = line.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return re.sub(r"([\\`*_\[\]|#~@])", r"\\\1", line)


def code(text):
    return "`" + re.sub(r"[`|]", "'", " ".join(str(text).split())) + "`"


def said(text):
    """The words of a reason, without the name of the test vector, and with readable codes."""
    line = _CODES.sub(lambda one: one[1].replace("', '", " or "), " ".join(str(text).split()))
    line = re.sub(r"\s+([,.:;)])", r"\1", " ".join(_VECTOR.sub(" ", line).split())).lstrip(" :,")
    if len(line) > LETTERS:
        line = line[:LETTERS].rsplit(" ", 1)[0] + " …"
    parts = _NAME.split(line.replace(" -- ", " – "))
    return "".join(code(part) if at % 2 else escaped(part) for at, part in enumerate(parts))


def listed(names, most=NAMES):
    more = len(names) - most
    return ", ".join(names[:most]) + (f" and {more} more" if more > 0 else "")


def mechanisms_of(row, most=NAMES):
    return listed(
        [code(name.removeprefix("CKM_")) for name in sorted(row.get("mechanisms", []))], most
    )


def test_name(test):
    """Without the folder and the parameters."""
    return code(test.split("[")[0].rsplit("/", 1)[-1])


def tests_text(number):
    return f"{number:,} test" + ("" if number == 1 else "s")


def table(head, rows, most=ROWS):
    shown = rows[:most]
    lines = [head, ["---"] * len(head), *shown]
    text = ["| " + " | ".join(line) + " |" for line in lines]
    text[0] = text[0].replace("|  |", "| |", 1)
    if len(rows) > len(shown):
        text += ["", f"{len(rows) - len(shown):,} more rows are in `ci.json` of the full report."]
    return [*text, ""]


def folded(title, lines, more="", opened=False):
    if not lines:
        return []
    start = "<details open>" if opened else "<details>"
    return [f"{start}<summary><b>{title}</b>{more}</summary>", "", *lines, "</details>", ""]


def how(facts, data):
    """Which tests ran, and with what."""
    chosen = facts.get("selection") or {}
    only = [f"{key} {chosen[key]}" for key in ("marker", "match") if chosen.get(key)]
    known = sorted(one["name"] for one in data if one.get("present"))
    workers = facts.get("workers") or 1
    profile = facts.get("profile") or "off"
    parts = [
        "only " + ", ".join(only) if only else "all tests",
        "without slow tests" if chosen.get("skip_slow") else "",
        "with destructive tests" if chosen.get("destructive") else "",
        "known answers: " + (", ".join(known) or "only the built-in ones") if data else "",
        f"{workers} worker" + ("" if workers == 1 else "s"),
        "no behaviour profile" if profile == "off" else f"behaviour profile: {profile}",
        f"pkcs11-check {facts['checker']}" if facts.get("checker") else "",
    ]
    return plain(" · ".join(filter(None, parts)))


def api_use(tests, profile):
    """How many functions of the module were used, and about how many calls that took.

    Some tests work for a fixed time. So the calls of the same build differ by some percent from
    run to run, and only the first two digits say something.
    """
    functions = (tests.get("coverage") or {}).get("function_coverage") or {}
    total = sum(
        (one.get("call_counters") or {}).get("total_calls") or 0 for one in (tests, profile)
    )
    return (
        f"{functions['called']}" if functions.get("called") else "–",
        f"≈ {int(float(f'{total:.1e}')):,}" if total else "–",
    )


def read(path):
    try:
        found = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return found if isinstance(found, dict) else {}
