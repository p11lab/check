"""The summary of a comparison: several builds side by side, out of the files of pkcs11-check.

pkcs11-check decides what is wrong and what differs. This file only shows it. If ci.json has no
builds, the summary of pkcs11-check stays as it is.
"""

from __future__ import annotations

import json
import os
import re
from collections import Counter
from pathlib import Path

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
#: What the profile says of an operation, the worst first.
MEASURED = {
    "wrong": "❌",
    "refused": "⛔",
    "right, some refused": "☑️",
    "worked, not checked": "➖",
    "worked": "✅",
    "right": "✅",
}
LEGEND = (
    "✅ passed · ❌ failed · 💥 crashed · ⏱️ no answer in time · ⚠️ deviation from the standard · "
    "– not run or not offered"
)
NOT_RUN = ("skipped", "not run", "not offered")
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
#: What the tables of this page say already.
IN_TABLES = (
    "build-result",
    "build-failures",
    "build-deviations",
    "different",
    "not-run",
)
MORE = "Each deviation of a build, and all that was measured, is in `page.md` of the full report."
COMPLETE = (
    "**Complete: all tests of these builds ran to the end.** "
    "This page shows what they found and does not judge it."
)
GREEN = (
    "Failed tests alone do not make a build red, because `fail-on-findings` is `auto`. "
    "A crash does."
)
NO_FAMILY = "Not about one mechanism"
#: How many rows, names and letters there are at most. All of them are in ci.json.
ROWS, NAMES, LETTERS = 60, 4, 180
#: For tests that one build passed and the other one did not run.
FEW_ROWS = 10
#: For the open tables of the profile and of the facts.
MEASUREMENTS = 20

_CODES = re.compile(r"\['(CKR_\w+(?:', 'CKR_\w+)*)'\]")
_NAME = re.compile(r"\b(C(?:K[A-Z])?_\w+)")
#: "[ecdsa_secp160k1_sha256_test.json:tc1-valid]" and "SigVer-SHA2-256-tc102:" are no reason.
_VECTOR = re.compile(r"[\[(]?[\w.:/-]*(?:\.json\b|\btc\d+)[\w.:/-]*[\])]?:?")
_CURVE = re.compile(
    r"secp\d+[kr]\d|sect\d+[kr]\d|brainpoolp\d+[rt]\d|ed25519|ed448|x25519|x448", re.I
)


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


class Page:
    def __init__(self, found, folders, expected, whole, only):
        self.found = found
        self.compared = found.get("comparison") or {}
        self.whole = whole
        self.only = only
        given = {one["id"]: one for one in found["builds"]}
        order = [name for name in dict.fromkeys([*expected, *folders]) if name in given]
        self.builds = {name: given[name] for name in [*order, *(set(given) - set(order))]}
        if not order:
            self.builds = given
        results = {name: read(folders[name] / "results.json") for name in order if name in folders}
        provenance = {name: one.get("provenance") or {} for name, one in results.items()}
        self.calls = {
            name: calls(one, read(folders[name] / "profile/results.json"))
            for name, one in results.items()
        }
        self.modules = {name: one.get("module") or {} for name, one in provenance.items()}
        self.tested = [
            self.how(one.get("facts") or {}, provenance.get(name, {}).get("test_data") or [])
            for name, one in self.builds.items()
        ]
        self.names = [name for name in self.builds if name in self.compared.get("builds", [])]
        self.libraries = {name: self.library(name) for name in self.builds}
        versions = set(self.libraries.values())
        self.heads = [
            plain(name) + (f"<br>{plain(self.libraries[name])}" if len(versions) > 1 else "")
            for name in self.names
        ]
        self.rows = [row for row in map(self.row, self.compared.get("differences", [])) if row]

    def library(self, name):
        found = self.modules.get(name, {}).get("crypto_libraries") or []
        texts = (f"{one.get('name', '')} {one.get('version', '')}".strip() for one in found)
        return ", ".join(dict.fromkeys(texts))

    @staticmethod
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

    def row(self, given):
        """A difference with one answer for each build. None if no build ran these tests."""
        if given["source"] != "tests":
            return None
        answers = {name: one for one in given["answers"] for name in one["builds"]}
        words = {name: answers.get(name, {}).get("result", "not run") for name in self.names}
        if all(word in NOT_RUN for word in words.values()):
            return None
        curves = {
            one.lower()
            for test in given["tests"]
            if ".json" in test
            for one in _CURVE.findall(test)
        }
        return {
            "family": given["family"],
            "mechanisms": set(given["mechanisms"]),
            "what": given.get("what") or "",
            "tests": list(given["tests"]),
            "curves": curves,
            "words": words,
            "answers": {
                name: {
                    key: value for key, value in answers.get(name, {}).items() if key != "builds"
                }
                for name in self.names
            },
            "cells": self.cells([answers.get(name, {}) for name in self.names]),
        }

    def cells(self, answers):
        """What each build did. If the codes show no difference, the words of the reasons do."""
        short = tuple(self.cell(one) for one in answers)
        return (
            short if len(set(short)) > 1 else tuple(self.cell(one, words=True) for one in answers)
        )

    @staticmethod
    def cell(answer, words=False):
        word = answer.get("result", "not run")
        sign = SIGNS.get(word) or plain(word)
        if word not in PROBLEMS:
            return sign
        function, code_of, text = (answer.get(key) for key in ("function", "answer", "text"))
        if function and code_of and code_of != "CKR_OK" and not (words and text):
            return f"{sign} {code(function)} answered {code(code_of)}"
        return f"{sign} {said(text)}" if text else sign

    def apart(self, one, other):
        """In how many tests these two builds did not do the same."""
        return sum(
            len(row["tests"])
            for row in self.rows
            if row["answers"][one] != row["answers"][other]
            and not {row["words"][one], row["words"][other]} <= set(NOT_RUN)
        )

    # The parts

    def folded(self, title, lines, more=""):
        if not lines:
            return []
        opened = " open" if self.whole else ""
        return [
            f"<details{opened}><summary><b>{title}</b>{more}</summary>",
            "",
            *lines,
            "</details>",
            "",
        ]

    def result(self):
        """What the checker decided, and each reason that is in none of the tables."""
        if self.only and not self.found.get("incomplete"):
            return [COMPLETE, "", *self.work()]
        good = self.found.get("result") == "pass"
        text = {"pass": "PASS", "fail": "FAIL"}.get(self.found.get("result"), "ERROR")
        if self.found.get("incomplete"):
            text = "INCOMPLETE" if self.only else f"{text} · INCOMPLETE"
        look = " · there are failures or deviations to look at" if self.found.get("review") else ""
        lines = [f"{'✅' if good else '❌'} **{text}**{look}", ""]
        points = [
            one
            for one in self.found.get("points", [])
            if one["kind"] not in IN_TABLES and one["level"] != "note"
        ]
        reasons = [f"- {plain(one['text'])}" for one in points]
        return [*lines, *reasons, *([""] if points else []), *self.work()]

    def work(self):
        """How much was done, in one line."""
        if not any(self.calls.values()):
            return []
        ran = sum(
            (one.get("counts") or {}).get(key) or 0
            for one in self.builds.values()
            for key in ("passed", *PROBLEMS)
        )
        known = [self.calls.get(name) or (0, False) for name in self.builds]
        total = calls_text(sum(one[0] for one in known), all(one[1] for one in known))
        return [f"{tests_text(ran)} ran and made {total} calls to the modules.", ""]

    def numbers(self):
        builds = self.builds
        rows = [
            [
                "result",
                *(
                    "✅ pass"
                    if one["result"] == "pass"
                    else f"❌ {plain(one['result'])}"
                    + (", incomplete" if one.get("incomplete") else "")
                    for one in builds.values()
                ),
            ]
        ]
        if self.only:
            states = (
                "❌ incomplete" if one.get("incomplete") else "complete" for one in builds.values()
            )
            rows = [["run", *states]]
        if any(self.libraries.values()):
            rows.append(
                ["crypto library", *(plain(self.libraries[name]) or "–" for name in builds)]
            )
        if len(set(self.tested)) > 1:
            rows.append(["how it was tested", *self.tested])
        offered = [len(self.modules.get(name, {}).get("mechanism_info") or {}) for name in builds]
        if any(offered):
            rows.append(["mechanisms", *(f"{one:,}" if one else "–" for one in offered)])
        for title, key in NUMBERS.items():
            values = [(one.get("counts") or {}).get(key) or 0 for one in builds.values()]
            if key in ALWAYS or any(values):
                rows.append([title, *(f"{one:,}" for one in values)])
        if len(self.names) > 1:
            first = self.names[0]
            cells = {name: f"{self.apart(first, name):,}" for name in self.names} | {first: "–"}
            title = f"tests that end differently than with {plain(first)}"
            rows.append([title, *(cells.get(name, "–") for name in builds)])
        lines = table(["", *map(plain, builds)], rows)
        if len(set(self.tested)) == 1:
            lines += [f"How it was tested: {self.tested[0]}", ""]
        green = [one for one in builds.values() if one["result"] == "pass"]
        if (
            not self.only
            and self.found.get("fail_on_findings") == "auto"
            and any((one.get("counts") or {}).get("failed") for one in green)
        ):
            lines += [GREEN, ""]
        return lines

    def alike(self):
        groups = []
        for name in self.names:
            same = (one for one in groups if not any(self.apart(name, other) for other in one))
            next(same, groups.append([]) or groups[-1]).append(name)
        lines = []
        for one in groups:
            if len(one) > 1:
                names = ", ".join(map(plain, one[:-1]))
                lines += [f"**No test ended differently with {names} and {plain(one[-1])}.**", ""]
        return lines

    def families(self):
        """The rows of each family, the largest first."""
        found = {}
        for row in self.rows:
            found.setdefault(row["family"], []).append(row)
        return sorted(
            found.items(), key=lambda one: (one[0] == NO_FAMILY, -number_of(one[1]), one[0])
        )

    def where(self):
        rows = []
        for family, ones in self.families():
            cells = []
            for name in self.names:
                count = Counter()
                for row in ones:
                    count[row["words"][name]] += len(row["tests"])
                told = [f"{SIGNS[w]} {count[w]:,}" for w in ("passed", *PROBLEMS) if count[w]]
                cells.append(" ".join(told) or "–")
            rows.append([f"**{plain(family)}**", *cells])
        if not rows:
            return []
        note = "Only tests that did not end the same with all builds are counted here."
        return ["#### Where they differ", "", note, "", *table(["", *self.heads], rows), LEGEND, ""]

    def details(self, rows, most=ROWS):
        """One line for each different pattern of answers. Its tests and mechanisms are together."""
        groups = {}
        for row in rows:
            dead = "crashed" in row["words"].values()
            key = (
                row["family"],
                row["what"],
                row["cells"],
                test_name(row["tests"][0]) if dead else "",
            )
            one = groups.setdefault(key, {"mechanisms": set(), "curves": set(), "tests": []})
            one["mechanisms"] |= row["mechanisms"]
            one["curves"] |= row["curves"]
            one["tests"] += row["tests"]
        lines = []
        for (_, what, cells, dead), one in groups.items():
            names = [
                mechanisms_of(one),
                code(what) if re.fullmatch(r"[\w.]+", what) else said(what),
            ]
            title = " · ".join(filter(None, names)) or test_name(one["tests"][0])
            extra = [listed(sorted(one["curves"])), dead if dead != title else ""]
            title = "<br>".join(filter(None, [title, *extra]))
            lines.append(
                (worst(cells), -len(one["tests"]), [title, *cells, f"{len(one['tests']):,}"])
            )
        lines.sort(key=lambda one: one[:2])
        return table(["what", *self.heads, "tests"], [one[2] for one in lines], most)

    def what(self):
        if len(self.names) == 2:
            return self.pair(*self.names)
        lines = [
            part
            for family, rows in self.families()
            for part in self.folded(
                plain(family), self.details(rows), f" · {tests_text(number_of(rows))}"
            )
        ]
        return ["#### What exactly", "", *lines] if lines else []

    def pair(self, old, new):
        """Two builds. What the second one does worse is what people look for, so it is open."""
        groups = {}
        for row in self.rows:
            kinds = tuple(
                "no" if w in NOT_RUN else "bad" if w in PROBLEMS else "good"
                for w in (row["words"][old], row["words"][new])
            )
            groups.setdefault(kinds, []).append(row)
        a, b = plain(old), plain(new)
        worse = groups.get(("good", "bad"), [])
        lines = [f"#### Passed with {a}, not with {b}: {tests_text(number_of(worse))}", ""]
        if worse:
            lines += self.details(worse)
        if set(groups) - {("good", "bad")}:
            lines += ["#### What else differs", ""]
        for kinds, title in {
            ("bad", "good"): f"Passed with {b}, not with {a}",
            ("no", "bad"): f"A problem with {b}, and {a} did not run it",
            ("bad", "no"): f"A problem with {a}, and {b} did not run it",
            ("bad", "bad"): "A problem with both, but another one",
            ("good", "no"): f"Passed with {a}, and {b} did not run it",
            ("no", "good"): f"Passed with {b}, and {a} did not run it",
        }.items():
            if rows := groups.get(kinds):
                most = FEW_ROWS if "bad" not in kinds else ROWS
                lines += self.folded(
                    title, self.details(rows, most), f" · {tests_text(number_of(rows))}"
                )
        return lines if groups else []

    def behaviour(self):
        """What the profile measured, and what the modules say of themselves."""
        rows = []
        for row in self.compared.get("differences", []):
            if row["source"] == "profile":
                answers = {name: one for one in row["answers"] for name in one["builds"]}
                words = [answers.get(name, {}).get("result", "") for name in self.names]
                cells = [self.measured(answers.get(name, {})) for name in self.names]
                place = min(list(MEASURED).index(one) if one in MEASURED else 9 for one in words)
                rows.append((place, [mechanisms_of(row), plain(row["what"]), *cells]))
        rows.sort()
        lines = []
        if rows:
            head = ["mechanism", "operation", *self.heads]
            title = "#### What the profile measured differently"
            lines += [title, "", *table(head, [one[1] for one in rows], MEASUREMENTS)]
        facts = []
        for one in self.compared.get("facts", []):
            answers = {name: a["result"] for a in one["answers"] for name in a["builds"]}
            what = " · ".join(filter(None, [mechanisms_of(one), plain(one["what"])]))
            facts.append([what, *(plain(answers.get(name, "–")) for name in self.names)])
        if facts:
            title = "#### What the modules say of themselves"
            lines += [title, "", *table(["", *self.heads], facts, MEASUREMENTS)]
        return lines

    @staticmethod
    def measured(answer):
        word = answer.get("result", "–")
        codes = "<br>".join(code(one) for one in answer.get("answers", []))
        text = " ".join(filter(None, [MEASURED.get(word), plain(word)]))
        return f"{text}<br>{codes}" if codes else text

    def only_some(self):
        offers = [
            [
                ", ".join(map(plain, one["builds"])),
                str(len(one["mechanisms"])),
                mechanisms_of(one, ROWS),
            ]
            for one in self.compared.get("offered_by", [])
        ]
        lines = []
        if offers:
            title = "#### Mechanisms that only some builds offer"
            lines += [title, "", *table(["offered by", "number", "mechanisms"], offers)]
        for one in self.compared.get("only_some", []):
            builds = ", ".join(map(plain, one["builds"]))
            lines += [f"{tests_text(len(one['tests']))} exist only with {builds}.", ""]
        return lines

    def common(self):
        """The failures that each build has are no difference, but they are to look at."""
        found = [
            {
                (one["outcome"], tuple(one["mechanisms"]), said(one["text"])): one
                for one in build.get("findings", [])
            }
            for build in self.builds.values()
        ]
        shared = [key for key in found[0] if all(key in one for one in found[1:])]
        rows = []
        for key in shared:
            word, _, text = key
            one = found[0][key]
            example = test_name(one["examples"][0]) if one.get("examples") else ""
            sign = SIGNS.get(word) or plain(word)
            rows.append([mechanisms_of(one), f"{sign} {text}", f"{one['tests']:,}", example])
        rows.sort(key=lambda one: worst([one[1]]))
        lines = table(["mechanism", "what", "tests", "example"], rows) if rows else []
        return self.folded("Failures that all builds have", lines, f" · {len(rows):,}")

    def text(self):
        names = ", ".join(map(plain, self.builds))
        lines = [
            f"### PKCS#11: {names}",
            "",
            *self.result(),
            *self.numbers(),
            *self.alike(),
            *self.where(),
            *self.what(),
            *self.behaviour(),
            *self.only_some(),
            *self.common(),
            MORE,
        ]
        return "\n".join(lines).rstrip("\n") + "\n"


def calls(*results):
    """The calls of the tests and of the profile, and whether each process could tell its own."""
    counted = [one["call_counters"] for one in results if one.get("call_counters")]
    total = sum(one.get("total_calls") or 0 for one in counted)
    return (total, all(one.get("complete") for one in counted)) if total else None


def calls_text(number, exact):
    return f"{number:,}" if exact else f"at least {number:,}"


def number_of(rows):
    return sum(len(row["tests"]) for row in rows)


def worst(cells):
    """The place of a row: a crash is before a failure, and that before a deviation."""
    places = [
        at for at, word in enumerate(PROBLEMS) for one in cells if one.startswith(SIGNS[word])
    ]
    return min(places, default=len(PROBLEMS))


def read(path):
    try:
        found = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return found if isinstance(found, dict) else {}


def reports(downloads, lines):
    """The folder of each build. An ID that two reports have belongs to none of them."""
    folders = [Path(line.strip()) for line in lines.splitlines() if line.strip()]
    if downloads:
        folders += [Path(downloads), *sorted(Path(downloads).glob("*/"))]
    found = {}
    for folder in folders:
        name = (read(folder / "ci.json").get("facts") or {}).get("variant_id")
        if name:
            found[name] = None if name in found else folder
    return {name: folder for name, folder in found.items() if folder}


def main():
    folder = Path(os.environ["P11LAB_REPORT_DIR"])
    found = read(folder / "ci.json")
    if not found.get("builds"):
        return
    try:
        expected = json.loads(os.environ.get("P11LAB_EXPECTED") or "[]")
    except ValueError:
        expected = []
    names = [str(one) for one in expected] if isinstance(expected, list) else []
    folders = reports(os.environ.get("P11LAB_DOWNLOADS"), os.environ.get("P11LAB_REPORTS", ""))
    page = Page(
        found,
        folders,
        names,
        os.environ.get("P11LAB_SUMMARY") == "full",
        os.environ.get("P11LAB_REPORT_ONLY") == "true",
    )
    (folder / "summary.md").write_text(page.text(), encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
