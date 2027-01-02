"""The page of one build. The real pkcs11-check reads and judges the small reports of this file."""

import json
import os
import shutil
import subprocess
import sys

import pytest

from conftest import ROOT

PAGE = ROOT / "scripts/page.py"
MODULE = {
    "file": {"basename": "libhsm.so", "sha256": "ab" * 32, "size": 1000},
    "manufacturer_id": "Example",
    "library_description": "Example HSM",
    "library_version": "3.4",
    "crypto_libraries": [{"file": "libcrypto.so.3", "name": "OpenSSL", "version": "3.5.1"}],
    "mechanism_info": {
        "CKM_AES_CBC": {"min_key_size": 16, "max_key_size": 32, "flags": 0x300},
        "CKM_RSA_PKCS": {"min_key_size": 1024, "max_key_size": 4096, "flags": 0x2800},
        "CKM_SHA256": {"min_key_size": 0, "max_key_size": 0, "flags": 0x400},
    },
}
AES_CBC, ENCRYPT = "0x1082", "C_Encrypt"
NOT_OFFERED = "The module does not offer the mechanism, or not for this use"
OUTCOMES = ("passed", "failed", "skipped", "xfailed", "crashed")


def passed(name, mechanism=AES_CBC, function=ENCRYPT):
    calls = {"by_mechanism": {mechanism: {"by_rv": {"0": 1}}}}
    counters = {"by_module": {"m": {"buckets": {"test": {"by_fn": {function: calls}}}}}}
    return {
        "nodeid": f"testcases/{name}",
        "outcome": "passed",
        "counted": [["pkcs11_call_counters", counters]],
    }


def found(name, text, *, outcome="fail", reason="accepted_invalid", severity="HIGH", **call):
    told = {
        "schema": 1,
        "reason": reason,
        "severity": severity,
        "outcome": outcome,
        "summary": text,
    }
    record = {
        "nodeid": f"testcases/{name}",
        "outcome": "failed" if outcome == "fail" else "skipped",
        "longrepr": text,
        "user_properties": [["pkcs11_classification", [{**told, "call": call}]]],
    }
    return record | ({"wasxfail": f"reason: {text}"} if outcome == "xfail" else {})


def deviation(name, text, reason="nonspec_reject", **call):
    return found(name, text, outcome="xfail", reason=reason, **call)


WRONG_KEY = found(
    "test_unwrap.py::test_wrong_type[1]",
    "wrong <CKA_KEY_TYPE>: accepted invalid (CKR_OK) -- must reject",
    severity="CRITICAL",
    function="C_UnwrapKey",
    answer="CKR_OK",
    mechanism="CKM_AES_CBC",
)
BAD_CODE = [
    deviation(
        f"test_sizes.py::test_size[{number}]",
        f"a key of {number} bytes: expected CKR_KEY_SIZE_RANGE, got CKR_GENERAL_ERROR",
        function="C_EncryptInit",
        answer="CKR_GENERAL_ERROR",
        mechanism="CKM_AES_CBC",
    )
    for number in (15, 17)
]
REFUSED = deviation(
    "test_sign.py::test_sign",
    "RSA_PKCS: advertised but not operational",
    reason="not_operational",
    function="C_SignInit",
    answer="CKR_MECHANISM_INVALID",
    mechanism="CKM_RSA_PKCS",
)
CRASH = "testcases/test_null.py::test_null_pointer"


class Reports:
    def __init__(self, folder):
        self.folder = folder

    def report(self, name, records, *, crashed=(), files_not_run=None):
        """The folder that `pkcs11-check ci` leaves, as far as somebody reads it."""
        folder = self.folder / name
        folder.mkdir()
        ended = [
            (one["nodeid"], "xfailed" if "wasxfail" in one else one["outcome"], one.get("longrepr"))
            for one in records
        ] + [(one, "crashed", "Segmentation fault") for one in crashed]
        files = {}
        for test, outcome, why in ended:
            target = test.partition("::")[0]
            new = {"target": target, "status": "passed", "counts": dict.fromkeys(OUTCOMES, 0)}
            unit = files.setdefault(target, {**new, "tests": []})
            unit["counts"][outcome] += 1
            if outcome in ("failed", "crashed"):
                unit["status"] = outcome
            if outcome not in ("passed", "skipped"):
                unit["tests"].append({"nodeid": test, "outcome": outcome, "longrepr": why})
        for target, reasons in (files_not_run or {}).items():
            counts = dict.fromkeys(OUTCOMES, 0) | {"skipped": sum(reasons.values())}
            one = {"target": target, "status": "passed", "counts": counts, "skip_reasons": reasons}
            files.setdefault(target, one)["skip_reasons"] = reasons
        units = list(files.values())
        counts = {kind: sum(unit["counts"][kind] for unit in units) for kind in OUTCOMES}
        results = {
            "tool": "pkcs11-check",
            "kind": "run",
            "summary": {**counts, "total": sum(counts.values()), "incomplete": False},
            "units": units,
            "run": {"complete": True, "selection": {}},
            "call_counters": {"total_calls": 12345},
            "coverage": {"function_coverage": {"called": 42, "uncalled_names": ["C_WaitForSlot"]}},
            "provenance": {
                "framework": {"version": "0.5.2"},
                "module": MODULE,
                "platform": {"system": "Linux", "machine": "x86_64"},
                "test_data": [{"name": "wycheproof", "present": True, "revision": "abc"}],
            },
        }
        (folder / "results.json").write_text(json.dumps(results), encoding="utf-8")
        lines = [{"$report_type": "SessionStart", "pytest_version": "9.0.0"}]
        for one in records:
            end = {"nodeid": one["nodeid"], "when": "teardown", "outcome": "passed"}
            own = {key: value for key, value in one.items() if key != "counted"}
            lines.append({"$report_type": "TestReport", **end, "when": "setup"})
            lines.append({"$report_type": "TestReport", "when": "call", **own})
            end["user_properties"] = one.get("counted", [])
            lines.append({"$report_type": "TestReport", **end})
        lines.append({"$report_type": "SessionFinish", "exitstatus": 1})
        text = "".join(json.dumps(line) + "\n" for line in lines)
        (folder / "report.jsonl").write_text(text, encoding="utf-8")
        return folder

    def judge(self, folder, *arguments):
        """pkcs11-check writes ci.json, as it does at the end of `ci`."""
        output = self.folder / f"{folder.name}-judged"
        command = [sys.executable, "-m", "pkcs11_check.report", "compare", "--id", "main-openssl"]
        command += ["--output-dir", str(output), *arguments, str(folder)]
        done = subprocess.run(command, capture_output=True, text=True, encoding="utf-8")
        assert (output / "ci.json").is_file(), done.stderr
        for path in output.iterdir():
            shutil.copy(path, folder)
        return folder

    def page(self, folder, **settings):
        environment = os.environ | {"P11LAB_REPORT_DIR": str(folder), "P11LAB_REPORT_ONLY": "true"}
        command = [sys.executable, "-X", "utf8", "-I", str(PAGE)]
        done = subprocess.run(
            command, env=environment | settings, capture_output=True, text=True, encoding="utf-8"
        )
        assert done.returncode == 0, done.stderr
        return (folder / "summary.md").read_text(encoding="utf-8")


@pytest.fixture
def reports(tmp_path):
    return Reports(tmp_path)


def in_order(page, *parts):
    places = [page.find(part) for part in parts]
    assert -1 not in places, (parts[places.index(-1)], page)
    assert places == sorted(places), (places, page)


def test_the_page_of_one_build(reports):
    records = [passed("test_aes.py::test_cbc"), passed("test_aes.py::test_cbc_2")]
    records += [WRONG_KEY, *BAD_CODE, REFUSED]
    page = reports.page(reports.judge(reports.report("one", records, crashed=[CRASH])))
    in_order(
        page,
        "### PKCS#11: Example 3.4 with OpenSSL 3.5.1",
        "**main-openssl**",
        "**Complete: all tests ran to the end.**",
        "| mechanisms | API functions used | API calls | ✅ passed | ❌ failed | 💥 crashed |",
        "| 3 | 42 | ≈ 12,000 | 2 | 1 | 1 | 3 | 0 |",
        "How it was tested: all tests · known answers: wycheproof",
        "#### What the module can do",
        "#### Crashes and failures: 2 tests, 2 causes",
        "#### Deviations from the standard: 3 tests, 2 causes",
        "#### Each mechanism",
    )
    assert "CI FAIL" not in page and "blocks" not in page


def test_problems_have_a_number_and_a_command_to_repeat_them(reports):
    page = reports.page(reports.judge(reports.report("one", [WRONG_KEY], crashed=[CRASH])))
    in_order(
        page,
        "| 1 | 💥&nbsp;crash |",
        "Segmentation fault",
        "| 2 | ❌&nbsp;critical | `C_UnwrapKey` | `AES_CBC` | wrong &lt;`CKA_KEY_TYPE`&gt;:",
        "<details><summary><b>Commands to repeat them</b></summary>",
        "1. `pkcs11-check test --module MODULE 'test_null.py::test_null_pointer'`",
        "2. `pkcs11-check test --module MODULE 'test_unwrap.py::test_wrong_type[1]'`",
    )
    assert "more cause" not in page


def test_the_operations_that_the_profile_measured(reports, monkeypatch):
    monkeypatch.syspath_prepend(str(PAGE.parent))
    from single import Build

    folder = reports.judge(reports.report("one", [passed("test_aes.py::test_cbc")]))
    build = Build({}, folder, {}, False, True)
    for name, measured in {
        "CKM_AES_CBC": {"CKF_ENCRYPT": {"right": 3}, "CKF_DECRYPT": {"right": 2, "refused": 1}},
        "CKM_RSA_PKCS": {"CKF_SIGN": {"refused": 4}, "CKF_VERIFY": {"wrong": 1, "right": 1}},
    }.items():
        build.module.mechanisms[name].operations.update(measured)
    page = "\n".join(build.families())
    in_order(
        page,
        "| | mechanisms | operations | ✅ passed |",
        "| **AES** | 1 | ✅ 1 ☑️ 1 | 1 |",
        "| **RSA** | 1 | ❌ 1 ⛔ 1 | – |",
        "| **Digests** | 1 | – | – |",
        "Operations, such as encrypt or sign",
    )


def test_a_crash_of_a_helper_process_is_named(reports):
    """The test itself went on and failed, so its outcome says nothing about a crash."""
    text = "module crashed with signal 11"
    died = found("test_null.py::test_helper", text, reason="crash", function="C_Sign")
    page = reports.page(reports.judge(reports.report("one", [died])))
    assert "| 1 | 💥&nbsp;crash |" in page and "in a helper process: " in page, page


def test_the_worst_problems_are_open_and_the_others_folded(reports):
    records = [
        found(
            f"test_many.py::test_{word}",
            f"{word} accepted",
            severity="CRITICAL" if word == "last" else "HIGH",
            function="C_CreateObject",
        )
        for word in [*(chr(97 + at) * 4 for at in range(12)), "last"]
    ]
    page = reports.page(reports.judge(reports.report("one", records)))
    parts = (
        "| 1 | ❌&nbsp;critical |",
        "| 10 | ❌&nbsp;high |",
        "<b>3 more causes</b>",
        "| 11 | ❌&nbsp;high |",
    )
    in_order(page, *parts)


def test_each_kind_of_deviation_is_explained(reports):
    page = reports.page(reports.judge(reports.report("one", [*BAD_CODE, REFUSED])))
    in_order(
        page,
        "| kind | what it means | causes | tests |",
        "| offered, but does not work | The module lists a mechanism or function, but ",
        "| wrong error code |",
        "<b>Offered, but does not work</b>",
        "| `C_SignInit` answered `CKR_MECHANISM_INVALID` | `RSA_PKCS` |",
        "<b>Wrong error code</b>",
        "| `C_EncryptInit` answered `CKR_GENERAL_ERROR` | `AES_CBC` |",
    )
    assert "xfail" not in page


def test_each_family_has_its_tests(reports):
    records = [passed("test_aes.py::test_cbc"), passed("test_aes.py::test_cbc_2")]
    records += [passed("test_info.py::test_info", "none", "C_GetInfo"), WRONG_KEY, REFUSED]
    page = reports.page(reports.judge(reports.report("one", records)))
    in_order(
        page,
        "| | mechanisms | ✅ passed | ❌ failed | ⚠️ deviations |",
        "| **AES** | 1 | 2 | 1 | – |",
        "| **RSA** | 1 | – | – | 1 |",
        "| **Digests** | 1 | – | – | – |",
        "| Not about one mechanism | – | 1 | – | – |",
    )


def not_run(name, why):
    return {
        "nodeid": f"testcases/{name}",
        "outcome": "skipped",
        "longrepr": ["a.py", 1, f"Skipped: {why}"],
    }


def test_every_test_that_did_not_run_has_a_reason(reports):
    """Half of the tests do not run. A reader wants to know whether something is missing."""
    records = [
        passed("test_aes.py::test_cbc"),
        not_run("a.py::test_1", "Duplicate ACVP AES KeyGen input; representative: tc1"),
        not_run("a.py::test_2", "Duplicate ACVP AES KeyGen input; representative: tc2"),
        not_run(
            "a.py::test_3", "DSA signature cannot be represented as PKCS#11 P1363: int too big"
        ),
        not_run("a.py::test_4", "Mechanism CKM_AES_GCM lacks required capability CKF_DECRYPT"),
        not_run("a.py::test_5", "something that nobody has thought of"),
    ]
    whole = {"testcases/acvp/test_cts.py": {"AES_CTS not supported by module": 7500}}
    # A unit repeats the reasons of its tests. Nothing may be counted twice.
    whole["testcases/a.py"] = {"AES_GCM not supported by module": 5}
    page = reports.page(reports.judge(reports.report("one", records, files_not_run=whole)))
    in_order(
        page,
        "| 1 | 0 | 0 | 0 | 7,505 |",
        "#### Not run: 7,505 tests",
        f"| {NOT_OFFERED} | 7,501 | `AES_CTS` 7,500, `AES_GCM` 1 |",
        "| Another test has the same input | 2 |  |",
        "| The test vector cannot be used with PKCS\\#11 | 1 |  |",
        "| Other reasons | 1 |  |",
        "<b>Functions that no test called</b> · 1",
        "`C_WaitForSlot`",
    )


def test_the_facts_of_the_module_are_one_click_away(reports):
    page = reports.page(reports.judge(reports.report("one", [passed("test_aes.py::test_cbc")])))
    facts = page[page.index("<b>Module, slot and token</b>") :]
    assert facts.index("| PKCS\\#11 |" if "| PKCS\\#11 |" in facts else "| Library |") < 200


def test_a_strict_run_says_what_blocks_it(reports):
    folder = reports.report("one", [WRONG_KEY], crashed=[CRASH])
    page = reports.page(reports.judge(folder), P11LAB_REPORT_ONLY="false")
    in_order(page, "❌ **FAIL**", "- **blocks**: 1 test crashed", "- to look at: 1 failure")
    assert "does not judge" not in page


def test_a_green_run_without_a_problem_is_short(reports):
    folder = reports.judge(reports.report("one", [passed("test_aes.py::test_cbc")]))
    page = reports.page(folder, P11LAB_REPORT_ONLY="false")
    assert "✅ **PASS**" in page
    assert "No test failed or crashed, and none found a deviation." in page
    assert "#### Crashes" not in page and "#### Deviations" not in page


def test_with_a_baseline_what_got_worse_is_first(reports):
    old = found("test_old.py::test_old", "an old one", function="C_CopyObject")
    new = found("test_new.py::test_new", "a new one", function="C_CreateObject")
    before = [passed("test_unwrap.py::test_wrong_type[1]", "none", "C_GetInfo"), old]
    before += [passed("test_gone.py::test_gone")]
    baseline = reports.judge(reports.report("before", before))
    folder = reports.report("now", [WRONG_KEY, old, new, REFUSED])
    reports.judge(folder, "--baseline", str(baseline), "--baseline-name", "v1.0.0")
    page = reports.page(folder, P11LAB_BASELINE_DIR=str(baseline), P11LAB_REPORT_ONLY="false")
    in_order(
        page,
        "| | mechanisms | API functions used | API calls | ✅ passed | ❌ failed |",
        "| **this build** | 3 | 42 | ≈ 12,000 | 0 | 3 |",
        "| v1.0.0 | 3 | 42 | ≈ 12,000 | 2 | 1 |",
        "#### Worse than v1.0.0: 1 test, 1 cause",
        "`C_UnwrapKey`",
        "#### New since v1.0.0: 2 tests, 2 causes",
        "a new one",
        "<details><summary><b>v1.0.0 has these too</b> · 1 test, 1 cause</summary>",
        "an old one",
        "<b>Gone since v1.0.0</b> · 1",
        "- `test_gone.py`",
        "<details><summary><b>Since v1.0.0: 3 worse · 0 better",
        "#### Deviations from the standard",
    )


def test_accepted_failures_are_named(reports, tmp_path):
    listed_ = found("test_unwrap.py::test_wrong_type[1]", "known", function="C_UnwrapKey")
    folder = reports.report("one", [listed_, REFUSED])
    known = tmp_path / "known.toml"
    name = "test_unwrap.py::test_wrong_type[1]"
    case = f"nodeid = '{name}'\nnote = 'known'\nreason = 'accepted_invalid'\n"
    known.write_text(f"version = 1\n[[case]]\n{case}", encoding="utf-8")
    page = reports.page(reports.judge(folder, "--known-failures", str(known)))
    assert "In the list of known failures" in page and name in page
    assert "#### Crashes" not in page


@pytest.mark.parametrize("only", ["true", "false"])
def test_what_stands_nowhere_else_is_said_at_the_top(reports, only, tmp_path):
    """Without judging too, a reader has to know what was not compared, and which helper crashed."""
    folder = reports.report("now", [WRONG_KEY])
    results = json.loads((folder / "results.json").read_text(encoding="utf-8"))
    results["summary"]["child_crash"] = 2
    (folder / "results.json").write_text(json.dumps(results), encoding="utf-8")
    reports.judge(folder, "--baseline", str(tmp_path / "nothing"), "--baseline-name", "v1")
    page = reports.page(folder, P11LAB_REPORT_ONLY=only)
    top = page[: page.index("#### What the module can do")]
    assert "2 crashes in helper processes" in top and "NOT COMPARED with v1: " in top
    assert ("1 failure" in top) == (only == "false")


def test_an_old_crash_is_first(reports):
    """It blocks the run, also if the baseline has it."""
    baseline = reports.judge(reports.report("before", [], crashed=[CRASH]))
    folder = reports.report("now", [WRONG_KEY], crashed=[CRASH])
    reports.judge(folder, "--baseline", str(baseline), "--baseline-name", "v1")
    page = reports.page(folder, P11LAB_BASELINE_DIR=str(baseline), P11LAB_REPORT_ONLY="false")
    in_order(page, "#### Crashes, v1 has them too: 1 test", "#### New since v1: 1 test")


@pytest.mark.parametrize("broken", ["incomplete", "no-log", "old-checker"])
def test_what_cannot_be_shown_keeps_the_page_of_the_checker(reports, broken, monkeypatch):
    """A half page would look like a whole one."""
    folder = reports.judge(reports.report("one", [WRONG_KEY]))
    if broken == "incomplete":
        found_ = json.loads((folder / "ci.json").read_text(encoding="utf-8"))
        (folder / "ci.json").write_text(json.dumps(found_ | {"incomplete": True}))
    elif broken == "no-log":
        (folder / "report.jsonl").unlink()
    before = (folder / "summary.md").read_text(encoding="utf-8")
    if broken == "old-checker":
        command = [sys.executable, "-X", "utf8", "-I", "-S", str(PAGE)]
        environment = os.environ | {"P11LAB_REPORT_DIR": str(folder)}
        done = subprocess.run(command, env=environment, capture_output=True, text=True)
        assert done.returncode == 0, done.stderr
    else:
        reports.page(folder)
    assert (folder / "summary.md").read_text(encoding="utf-8") == before


def test_the_only_report_of_a_comparison_has_the_same_page(reports, tmp_path):
    """`p11lab/check/compare` with one report decides about it again in another folder."""
    folder = reports.judge(reports.report("one", [WRONG_KEY]))
    other = tmp_path / "compared"
    other.mkdir()
    shutil.copy(folder / "ci.json", other)
    assert "| 1 | ❌&nbsp;critical |" in reports.page(other, P11LAB_REPORTS=f"{folder}\n")
