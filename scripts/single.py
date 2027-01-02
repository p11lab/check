"""The page of one build: what the module can do, what went wrong, and how to repeat it.

It uses the parts of pkcs11-check that put many tests into few causes. A version without them
keeps its own page.
"""

from __future__ import annotations

import re
from collections import Counter

from pkcs11_check.core.compare_results import normalize_target
from pkcs11_check.core.deviations import kind_of
from pkcs11_check.core.quality_audit import classify_skip_reason
from pkcs11_check.raw import types_std
from pkcs11_check.report.page.causes import causes, facts_of
from pkcs11_check.report.page.compose import sections, since_section
from pkcs11_check.report.page.crash import places_text
from pkcs11_check.report.page.facts import module_of, number_of, rows
from pkcs11_check.report.page.families import by_family, family_of
from pkcs11_check.report.page.mechanisms import MARKS, state_of
from pkcs11_check.report.page.run import read_run
from pkcs11_check.report.page.text import repeat_command

from shared import (
    ALWAYS,
    NO_FAMILY,
    NUMBERS,
    api_use,
    code,
    folded,
    how,
    listed,
    mechanisms_of,
    plain,
    read,
    said,
    table,
    tests_text,
)

COMPLETE = (
    "**Complete: all tests ran to the end.** This page shows what they found and does not judge it."
)
LEVELS = {
    "fail": "**blocks**",
    "review": "to look at",
    "show": "does not block",
    "note": "note",
}
#: What the tables of the page show.
SHOWN_BELOW = {
    "crash",
    "regression",
    "new-failure",
    "not-listed",
    "old-failure",
    "new-deviation",
    "old-deviation",
}
#: What each kind of deviation means for somebody who reads it for the first time.
MEANING = {
    "offered, but does not work": "The module lists a mechanism or function, "
    "but refuses a valid request.",
    "wrong error code": "The module refused a request, but not with the code of the standard.",
    "differs from the standard": "The module did not do what the standard says, "
    "but this is milder than a failure.",
    "works, but is not announced": "It works, although the module does not list it.",
}
NOT_OFFERED = "The module does not offer the mechanism, or not for this use"
OTHER = "Other reasons"
#: The groups of pkcs11-check, and what its last one holds.
NOT_RUN = {
    "missing_capability": NOT_OFFERED,
    "test_data_missing": "No test data",
    "framework_constraint": "Needs an option, a PIN or another set-up",
    "not_implemented": "The test is not written yet",
}
REASONS = (
    (re.compile(r"^Duplicate\b|\brepresentative:"), "Another test has the same input"),
    (
        re.compile(r"represent(able|ed)|PKCS#11-neutral|cannot express|param mapping", re.I),
        "The test vector cannot be used with PKCS\\#11",
    ),
)
_MECHANISM = re.compile(r"(?:Mechanism )?(?:CKM_)?([A-Z][A-Z0-9]*_[A-Z0-9_]+)\b")
LEGEND = (
    "Operations, such as encrypt or sign: ✅ right · ☑️ right, but some requests were refused · "
    "⛔ refused · ❌ wrong · ➖ worked, but the result has no check"
)
#: How many problems are open.
OPEN = 10
#: GitHub refuses a summary of 1 MiB.
LIMIT = 1_000_000


def causes_text(number):
    return f"{number:,} cause" + ("" if number == 1 else "s")


def number_or_dash(number):
    return f"{number:,}" if number else "–"


def capital(text):
    return text[:1].upper() + text[1:]


class Build:
    """``found`` is ci.json. The results are in ``folder``, and older ones in ``older``."""

    def __init__(self, found, folder, older, whole, only):
        self.found, self.folder, self.whole, self.only = found, folder, whole, only
        self.run = read_run(folder)
        self.results = read(folder / "results.json")
        self.module = module_of(self.run)
        self.older = older
        self.causes = {
            case.name: cause for cause in causes(self.run.cases.values()) for case in cause.tests
        }

    def heading(self):
        facts, module = self.found.get("facts") or {}, self.module
        words = dict(rows(module)).get("Library") or ""
        maker, *_, version = words.split(" · ") if " · " in words else (words, "")
        name = " ".join(filter(None, [maker, version.removeprefix("version ")]))
        name = name or plain(module.file.get("basename") or facts.get("module") or "a module")
        crypto = " and ".join(map(plain, module.crypto))
        about = [
            f"**{plain(facts['variant_id'])}**" if facts.get("variant_id") else "",
            code(facts["sha"][:7]) if facts.get("sha") else "",
            code(module.file.get("basename")) if module.file.get("basename") else "",
            words,
            module.system,
        ]
        title = f"### PKCS#11: {name}" + (f" with {crypto}" if crypto else "")
        return [title, "", " · ".join(filter(None, about)), ""]

    def result(self):
        """What the checker decided. In a collection nobody decides, so there is less to say."""
        elsewhere = {"measurement", "own-result"} | (SHOWN_BELOW if self.only else set())
        points = [
            one
            for one in self.found.get("points", [])
            # The tests that crashed have a number below, and a helper process has none.
            if one["kind"] not in elsewhere or "helper process" in one["text"]
        ]
        if self.only:
            lines = [COMPLETE, ""]
            reasons = [f"- {plain(one['text'])}" for one in points]
        else:
            look = " · there is something to look at" if self.found.get("review") else ""
            passed = self.found.get("result") == "pass"
            lines = [("✅ **PASS**" if passed else "❌ **FAIL**") + look, ""]
            reasons = [f"- {LEVELS[one['level']]}: {plain(one['text'])}" for one in points]
        return [*lines, *reasons, *([""] if reasons else [])]

    def numbers(self):
        counts = self.found.get("counts") or {}
        runs = [("**this build**", self.folder, self.module, counts)]
        for name, folder in self.older.items():
            before = read(folder / "results.json").get("summary") or {}
            runs.append((name, folder, module_of(read_run(folder)), before))
        shown = {
            title: key
            for title, key in NUMBERS.items()
            if key in ALWAYS or any(numbers.get(key) for *_, numbers in runs)
        }
        head = ["mechanisms", "API functions used", "API calls", *shown]
        lines = []
        for name, folder, module, numbers in runs:
            use = api_use(read(folder / "results.json"), read(folder / "profile/results.json"))
            ends = [f"{numbers.get(key) or 0:,}" for key in shown.values()]
            lines.append([name, f"{len(module.mechanisms):,}", *use, *ends])
        if self.older:
            head = ["", *head]
        else:
            lines = [line[1:] for line in lines]
        data = (self.results.get("provenance") or {}).get("test_data") or []
        times = [
            f"{plain(one['name'])} {one['seconds'] / 60:.0f} min"
            for one in self.found.get("phases") or []
            if one.get("seconds", 0) >= 60
        ]
        told = " · ".join([how(self.found.get("facts") or {}, data), *times])
        return [*table(head, lines), f"How it was tested: {told}", ""]

    def families(self):
        """Each family with what the profile measured and how the tests ended that used it."""
        ends = {outcome: Counter() for outcome in ("passed", "failed", "crashed", "xfailed")}
        known = {
            getattr(types_std, name, None) or number_of(name): name
            for name in self.module.mechanisms
        }
        same = {"timeout": "crashed", "error": "failed"}
        for case in self.run.cases.values():
            into = ends.get(same.get(case.outcome, case.outcome))
            if into is None:
                continue
            if case.outcome == "passed":
                names = {known[number] for number, _ in case.used if number in known}
            else:
                names = {facts_of(case).mechanism} - {None}
            into.update({family_of(name) for name in names} or {NO_FAMILY})
        titles = {"✅ passed": "passed", "❌ failed": "failed"}
        titles |= {"💥 crashed": "crashed"} if ends["crashed"] else {}
        titles |= {"⚠️ deviations": "xfailed"}
        offered = by_family(self.module.mechanisms)
        measured = {
            family: Counter(
                state_of(operation)
                for name in names
                for operation in self.module.mechanisms[name].operations.values()
            )
            for family, names in offered.items()
        }
        tried = any(measured.values())
        lines = []
        for family in dict.fromkeys([*offered, *(one for each in ends.values() for one in each)]):
            if family == NO_FAMILY:
                continue
            states = measured.get(family, {})
            signs = " ".join(
                f"{sign} {states[state]}"
                for state, sign in MARKS.items()
                if state != "none" and states.get(state)
            )
            number = str(len(offered[family])) if family in offered else "–"
            row = [f"**{family}**", number, *([signs or "–"] if tried else [])]
            lines.append([*row, *(number_or_dash(ends[key][family]) for key in titles.values())])
        if any(each[NO_FAMILY] for each in ends.values()):
            row = [NO_FAMILY, "–", *(["–"] if tried else [])]
            lines.append([*row, *(number_or_dash(ends[key][NO_FAMILY]) for key in titles.values())])
        if not lines:
            return []
        head = ["", "mechanisms", *(["operations"] if tried else []), *titles]
        notes = [LEGEND + ".", ""] if tried else []
        notes += ["The other numbers are tests. A test that used two families is in both.", ""]
        return ["#### What the module can do", "", *table(head, lines), *notes]

    # The problems

    def problem(self, number, one):
        """The row of a finding in ci.json, with what only the results know."""
        cause = self.causes.get(next(iter(one.get("examples") or []), None))
        ending = cause.ending if cause else ""
        sign = {"crashed": "💥&nbsp;crash", "timeout": "⏱️&nbsp;no&nbsp;answer"}.get(ending)
        if not sign:
            severity = str(one.get("severity") or "").lower()
            words = {"xfailed": "⚠️&nbsp;deviation", "skipped": "–&nbsp;not&nbsp;run"}
            sign = words.get(one["outcome"]) or f"❌&nbsp;{severity or plain(one['outcome'])}"
        function, answer, text = one.get("function"), one.get("answer"), said(one.get("text") or "")
        if function and answer and answer != "CKR_OK" and answer not in text:
            text = f"answered {code(answer)}: {text}"
        if ending and one["outcome"] not in ("crashed", "timeout"):  # The test itself went on.
            text = f"in a helper process: {text}"
        if cause and cause.death and cause.death.places:
            text += f"<br>in {code(places_text(cause.death.places))}"
        where = mechanisms_of(one)
        if cause and cause.keys:
            where += ("<br>" if where else "") + listed([plain(key) for key in cause.keys])
        called = code(function) if function else ""
        return [str(number), sign, called, where, text, f"{one['tests']:,}"]

    def problems(self, title, found, start, shown=OPEN):
        """The worst are open, the others one click away, and each number has its command."""
        head = ["", "", "function", "mechanism", "what happened", "tests"]
        lines = [self.problem(at, one) for at, one in enumerate(found, start)]
        out = [f"#### {title}: {self.size(found)}", ""]
        out += table(head, lines[:shown])
        rest = lines[shown:]
        if rest:
            more = causes_text(len(rest)).replace(" ", " more ", 1)
            out += folded(more, table(head, rest, 200), "", self.whole)
        commands = [
            f"{at}. {code(command)}"
            for at, one in enumerate(found, start)
            if one.get("examples") and (command := repeat_command(one["examples"][0]))
        ]
        note = "Put in the path of the module, and set `P11TEST_PIN`."
        return out + folded(
            "Commands to repeat them", [note, "", *commands, ""] if commands else [], "", self.whole
        )

    @staticmethod
    def size(found):
        return f"{tests_text(sum(one['tests'] for one in found))}, {causes_text(len(found))}"

    def what_went_wrong(self):
        found = self.found.get("findings") or []
        if not found:
            return []
        groups = {
            state: [one for one in found if (one.get("state") or "") == state]
            for state in ("", "regression", "new", "old")
        }
        name = plain((self.found.get("baseline") or {}).get("name") or "the baseline")
        titles = {
            "": "Crashes and failures",
            "regression": f"Worse than {name}",
            "new": f"New since {name}",
        }
        # A crash blocks the run, also an old one. So it is never folded.
        crashes = [one for one in groups["old"] if one["outcome"] == "crashed"]
        old = [one for one in groups["old"] if one["outcome"] != "crashed"]
        out, number = [], 1
        parts = [(titles[state], groups[state]) for state in titles]
        for title, ones in [(f"Crashes, {name} has them too", crashes), *parts]:
            if ones:
                out += self.problems(title, ones, number)
                number += len(ones)
        if old:
            lines = self.problems("", old, number, shown=len(old))[2:]
            out += folded(f"{name} has these too", lines, f" · {self.size(old)}", self.whole)
        return out

    def since(self):
        """What is different from an older report, also what got better."""
        baseline = self.found.get("baseline") or {}
        gone = [f"- {code(name)}" for name in baseline.get("vanished") or []]
        title = f"Gone since {plain(baseline.get('name'))}"
        out = folded(title, [*gone, ""] if gone else [], f" · {len(gone)}", self.whole)
        for name, folder in self.older.items():
            part = since_section(self.run, read_run(folder), name)
            out += folded(part.title, [*part.lines, ""], "", self.whole)
        return out

    def deviations(self):
        found = causes(self.run.cases.values(), {"xfailed"})
        if not found:
            return []
        kinds = {kind: [] for kind in MEANING}
        for one in sorted(found, key=lambda one: -len(one.tests)):
            kinds.setdefault(kind_of(one.reason), []).append(one)
        kinds = {kind: ones for kind, ones in kinds.items() if ones}
        tests = {kind: sum(len(one.tests) for one in ones) for kind, ones in kinds.items()}
        size = f"{tests_text(sum(tests.values()))}, {causes_text(len(found))}"
        out = [f"#### Deviations from the standard: {size}", ""]
        out += table(
            ["kind", "what it means", "causes", "tests"],
            [
                [kind, MEANING.get(kind, ""), f"{len(ones):,}", f"{tests[kind]:,}"]
                for kind, ones in kinds.items()
            ],
        )
        for kind, ones in kinds.items():
            more = f" · {tests_text(tests[kind])}, {causes_text(len(ones))}"
            head = ["what", "mechanism", "example", "tests"]
            lines = table(head, [self.deviation(one) for one in ones], 200)
            out += folded(capital(kind), lines, more, self.whole)
        return out

    @staticmethod
    def deviation(one):
        what = code(one.function) if one.function else ""
        if one.answer and one.answer != "CKR_OK":
            what = f"{what} answered {code(one.answer)}" if what else code(one.answer)
        where = mechanisms_of({"mechanisms": list(one.mechanisms)})
        if one.keys:
            where += ("<br>" if where else "") + listed([plain(key) for key in one.keys])
        return [what, where, said(one.text), f"{len(one.tests):,}"]

    # What the checker has in a good form already

    def not_run(self):
        """Why tests did not run. A file that was skipped as a whole has its reasons in its unit."""
        reasons, named = Counter(), set()
        for case in self.run.cases.values():
            if case.outcome == "skipped":
                reasons[case.text] += 1
                named.add(case.name.partition("::")[0])
        for unit in self.results.get("units") or []:
            if normalize_target(str(unit.get("target"))).partition("::")[0] not in named:
                reasons.update(unit.get("skip_reasons") or {})
        groups, missing = Counter(), Counter()
        for reason, number in reasons.items():
            kind = NOT_RUN.get(classify_skip_reason(reason))
            if kind is None:
                kind = next((words for rule, words in REASONS if rule.search(reason)), OTHER)
            groups[kind] += number
            if kind == NOT_OFFERED and (name := _MECHANISM.match(reason)):
                missing[name[1]] += number
        unknown = ((self.found.get("counts") or {}).get("skipped") or 0) - sum(groups.values())
        if unknown > 0:
            groups[OTHER] += unknown
        if not groups:
            return []
        most = ", ".join(f"{code(name)} {number:,}" for name, number in missing.most_common(6))
        lines = [
            [kind, f"{number:,}", most if kind == NOT_OFFERED else ""]
            for kind, number in sorted(groups.items(), key=lambda one: (one[0] == OTHER, -one[1]))
        ]
        out = [f"#### Not run: {tests_text(sum(groups.values()))}", ""]
        out += table(["why", "tests", "most of them"], lines)
        functions = (self.results.get("coverage") or {}).get("function_coverage") or {}
        never = sorted(functions.get("uncalled_names") or [])
        title = "Functions that no test called"
        return out + folded(
            title, [listed(list(map(code, never)), 200), ""] if never else [], f" · {len(never)}"
        )

    def accepted(self):
        groups = {}
        for one in self.found.get("known_failures") or []:
            decision = str(one["decision"]).replace("expected", "as listed").replace("_", " ")
            groups.setdefault(decision, []).append(code(str(one["nodeid"]).split("testcases/")[-1]))
        lines = [
            f"- {plain(decision)} ({len(names):,}): {listed(names, 100)}"
            for decision, names in groups.items()
        ]
        number = sum(map(len, groups.values()))
        title = "In the list of known failures"
        return folded(title, [*lines, ""] if lines else [], f" · {number:,}", self.whole)

    def rest(self):
        """The mechanisms, and below them what only some readers need."""
        parts = {part.title.split(":")[0].split(" (")[0]: part for part in sections(self.run, [])}
        out = []
        if (part := parts.get("Mechanisms")) and part.lines:
            notes = [
                one["text"] for one in self.found.get("points", []) if one["kind"] == "measurement"
            ]
            notes = [line for text in notes for line in (f"Note: {plain(text)}.", "")]
            out += ["#### Each mechanism", "", *notes, *part.lines, ""]
        out += self.accepted()
        out += self.not_run()
        facts = [line for line in parts["Module and token"].lines if line.startswith("|")]
        out += folded("Module, slot and token", [*facts, ""] if facts else [])
        title = "Choices where the standard permits several"
        if (part := parts.get(title)) and part.lines:
            out += folded(title, [*part.lines, ""])
        if part := parts.get(""):
            out += [*part.lines, ""]
        return out

    def text(self):
        problems = [*self.what_went_wrong(), *self.since(), *self.deviations()]
        if not problems and not self.found.get("known_failures"):
            problems = ["No test failed or crashed, and none found a deviation.", ""]
        lines = [
            *self.heading(),
            *self.result(),
            *self.numbers(),
            *self.families(),
            *problems,
            *self.rest(),
        ]
        text = "\n".join(lines).rstrip("\n") + "\n"
        if self.whole:  # Also the parts that the checker made.
            text = text.replace("<details>", "<details open>")
        return text if len(text.encode()) < LIMIT else None


def page_of(found, folder, older, whole, only):
    """The page, or None if only the checker can tell what there is."""
    if found.get("incomplete") or found.get("result") not in ("pass", "fail"):
        return None
    if not (folder / "report.jsonl").is_file():
        return None
    build = Build(found, folder, older, whole, only)
    return build.text() if build.run.has_names else None
