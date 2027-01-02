"""The page with several builds side by side, out of the files of pkcs11-check."""

import json
import subprocess
import sys

import pytest

from conftest import COMPARE, ROOT

PAGE = ROOT / "scripts/page.py"
COUNTS = {"passed": 9000, "failed": 2, "crashed": 0, "timeout": 0, "skipped": 7, "xfailed": 3}
ECDSA = "wycheproof/test_ecdsa.py::test_ecdsa[ecdsa_secp160k1_sha256_test.json:tc{}-valid]"


def difference(what, tests, mechanisms=(), family="Elliptic curves", **answers):
    """``answers``: the word of each build, or the word and what the module said."""
    rows = []
    for build, told in answers.items():
        word, more = told if isinstance(told, tuple) else (told, {})
        rows.append({"builds": [build], "result": word, **more})
    return {
        "source": "tests",
        "family": family,
        "mechanisms": [f"CKM_{name}" for name in mechanisms],
        "what": what,
        "tests": list(tests),
        "answers": rows,
    }


def comparison(*builds, differences=(), **more):
    points = more.pop("points", [])
    return {
        "schema": "pkcs11-check/ci/1",
        "result": more.pop("result", "pass"),
        "incomplete": more.pop("incomplete", False),
        "review": more.pop("review", False),
        "headline": "CI PASS",
        "points": points,
        "fail_on_findings": more.pop("fail_on_findings", "auto"),
        "counts": COUNTS,
        "builds": [
            {
                "id": name,
                "result": "pass",
                "counts": COUNTS,
                "findings": more.get("findings", []),
                "facts": {},
                "incomplete": False,
            }
            for name in builds
        ],
        "comparison": {
            "builds": list(builds),
            "tests": {"common": 9012, "identical": 9000, "different": 12},
            "differences": list(differences),
            "only_some": more.pop("only_some", []),
            "offered_by": more.pop("offered_by", []),
            "facts": [],
        },
    }


@pytest.fixture
def make(tmp_path):
    def run(found, *, expected="", summary="folded", libraries=None, report_only="false"):
        report, downloads = tmp_path / "report", tmp_path / "downloads"
        report.mkdir(exist_ok=True)
        (report / "ci.json").write_text(json.dumps(found), encoding="utf-8")
        (report / "summary.md").write_text("of the checker\n", encoding="utf-8")
        for name, library in (libraries or {}).items():
            folder = downloads / f"report-{name}"
            folder.mkdir(parents=True, exist_ok=True)
            own = {"facts": {"variant_id": name}}
            (folder / "ci.json").write_text(json.dumps(own), encoding="utf-8")
            module = {"crypto_libraries": [library], "mechanism_info": {"CKM_AES_CBC": {}}}
            data = [{"name": "wycheproof", "present": True}, {"name": "acvp", "present": True}]
            data += [{"name": "cctv", "present": False}]
            results = {
                "provenance": {"module": module, "test_data": data},
                "call_counters": {"total_calls": 621251},
                "coverage": {"function_coverage": {"available": 104, "called": 77}},
            }
            (folder / "results.json").write_text(json.dumps(results), encoding="utf-8")
        environment = {
            "P11LAB_REPORT_DIR": str(report),
            "P11LAB_DOWNLOADS": str(downloads),
            "P11LAB_REPORTS": "",
            "P11LAB_EXPECTED": expected,
            "P11LAB_SUMMARY": summary,
            "P11LAB_REPORT_ONLY": report_only,
        }
        command = [sys.executable, str(PAGE)]
        done = subprocess.run(command, env=environment, capture_output=True, text=True)
        assert done.returncode == 0, done.stderr
        return (report / "summary.md").read_text(encoding="utf-8")

    return run


def rejected(number):
    text = f"Valid ECDSA sig ecdsa_secp160k1_sha256_test.json:tc{number}-valid rejected by module"
    return "failed", {"text": text}


def test_an_answer_is_under_the_name_of_its_build(make):
    row = difference(
        None, [ECDSA.format(1)], ["ECDSA"], one="passed", two=rejected(1), three="passed"
    )
    page = make(comparison("one", "two", "three", differences=[row]))
    assert "| what | one | two | three | tests |" in page
    assert "| `ECDSA`<br>secp160k1 | ✅ | ❌ Valid ECDSA sig rejected by module | ✅ | 1 |" in page


def test_each_build_keeps_its_column_and_equal_results_are_one_sentence(make):
    """OpenSSL 3.5 is not OpenSSL 4.0, also if no test ended differently."""
    row = difference(
        None, [ECDSA.format(1)], ["ECDSA"], ssl35="passed", ssl40="passed", aws="failed"
    )
    page = make(
        comparison("aws", "ssl35", "ssl40", differences=[row]),
        expected='["ssl35", "ssl40", "aws"]',
        libraries={
            "ssl35": {"name": "OpenSSL", "version": "3.5.10"},
            "ssl40": {"name": "OpenSSL", "version": "4.0.4"},
            "aws": {"name": "AWS-LC", "version": "5.2.0"},
        },
    )
    head = "ssl35<br>OpenSSL 3.5.10 | ssl40<br>OpenSSL 4.0.4 | aws<br>AWS-LC 5.2.0"
    assert f"| what | {head} | tests |" in page
    assert "No test ended differently with ssl35 and ssl40." in page
    assert "| tests that end differently than with ssl35 | – | 0 | 1 |" in page


def test_one_reason_is_one_row_with_all_its_tests(make):
    """The name of a test vector says nothing about the fault."""
    rows = [
        difference(None, [ECDSA.format(n)], [name], one="passed", two=rejected(n))
        for n, name in ((1, "ECDSA"), (2, "ECDSA"), (3, "ECDSA_SHA256"))
    ]
    page = make(comparison("one", "two", differences=rows))
    assert page.count("rejected by module") == 1
    assert "| `ECDSA`, `ECDSA_SHA256`<br>secp160k1 | ✅ | ❌ Valid" in page and "| 3 |" in page


def test_one_code_for_two_reasons_shows_the_reasons(make):
    """Or a row says that the builds differ, and nobody sees in what."""
    refused = {"function": "C_Sign", "answer": "CKR_GENERAL_ERROR"}
    answers = {name: ("failed", {**refused, "text": f"reason {name}"}) for name in ("one", "two")}
    page = make(
        comparison("one", "two", differences=[difference("C_Sign", ["a.py::x"], **answers)])
    )
    assert "| `C_Sign` | ❌ reason one | ❌ reason two | 1 |" in page


def test_a_list_of_codes_is_words(make):
    text = "expected ['CKR_DATA_INVALID', 'CKR_HOST_MEMORY'], got CKR_OK"
    answer = ("xfailed", {"function": "C_Sign", "answer": "CKR_OK", "text": text})
    row = difference("C_Sign", ["a.py::one"], ["ECDSA"], one="passed", two=answer)
    page = make(comparison("one", "two", differences=[row]))
    assert "⚠️ expected `CKR_DATA_INVALID` or `CKR_HOST_MEMORY`, got `CKR_OK`" in page
    assert "What else differs" not in page


def test_two_builds_show_what_only_one_of_them_does_wrong(make):
    error = {"function": "C_Sign", "answer": "CKR_GENERAL_ERROR"}
    dead = ("crashed", {"function": "C_Sign", "text": "Segmentation fault"})
    rows = [
        difference("C_Sign", ["a.py::one"], ["ECDSA"], old="passed", new=("failed", error)),
        difference("C_Sign", ["a.py::two[x]"], ["ECDSA"], old=dead, new="passed"),
        difference(
            "C_Sign", ["a.py::three"], ["ML_DSA"], old="not offered", new=("xfailed", error)
        ),
        difference("C_Sign", ["a.py::four"], ["ML_DSA"], old="not offered", new="passed"),
    ]
    page = make(comparison("new", "old", differences=rows), expected='["old", "new"]')
    titles = [
        "#### Passed with old, not with new: 1 test",
        "<b>Passed with new, not with old</b> · 1 test",
        "<b>A problem with new, and old did not run it</b> · 1 test",
    ]
    places = [page.index(title) for title in titles]
    assert places == sorted(places)
    # The first one is what people look for, so it is open. A crash names its test.
    assert "<details" not in page[places[0] : page.index("`C_Sign` answered `CKR_GENERAL_ERROR`")]
    assert "`test two`" not in page and "`a.py::two`" in page
    assert "| **Elliptic curves** | ✅ 1 💥 1 | ✅ 2 ❌ 1 ⚠️ 1 |" in page


def test_a_curve_is_named_only_for_a_test_vector(make):
    row = difference(
        None, ["a.py::misused[RSA_PKCS-ed25519]"], ["RSA_PKCS"], one="passed", two="failed"
    )
    page = make(comparison("one", "two", differences=[row]))
    assert "| `RSA_PKCS` | ✅ | ❌ | 1 |" in page


def test_what_only_passes_is_a_short_list(make):
    names = [f"test_{n}" for n in range(30)]
    rows = [difference(one, [f"a.py::{one}"], one="skipped", two="passed") for one in names]
    page = make(comparison("one", "two", differences=rows))
    assert page.count("| – not run | ✅ | 1 |") == 10 and "20 more rows are in" in page


def test_what_no_build_ran_is_left_out(make):
    row = difference(None, ["a.py::one"], ["ECDSA"], one="skipped", two="not offered")
    page = make(comparison("one", "two", differences=[row]))
    assert "a.py::one" not in page and "Elliptic curves" not in page
    assert "No test ended differently" in page


def test_the_first_lines_tell_what_is_wrong_or_missing(make):
    points = [
        {"kind": "missing", "level": "fail", "text": "there is no report of nss"},
        {"kind": "build-result", "level": "fail", "text": "one: when its report was made, …"},
        {"kind": "no-list", "level": "note", "text": "only the given reports were looked at"},
    ]
    found = comparison("one", "two", result="fail", incomplete=True, points=points)
    page = make(found)
    top = page.partition("| |")[0]
    assert "❌ **FAIL · INCOMPLETE**" in top and "- there is no report of nss" in top
    assert "when its report was made" not in page and "only the given" not in page
    assert "✅ **PASS**" in make(comparison("one", "two"))
    assert "to look at" in make(comparison("one", "two", review=True)).partition("| |")[0]


def test_a_green_build_with_failures_is_explained(make):
    """Or nobody understands why 765 failures are green and 66 with a crash are red."""
    points = [{"kind": "build-failed", "level": "fail", "text": "1 build failed: two"}]
    found = comparison("one", "two", result="fail", points=points, fail_on_findings="auto")
    found["builds"][1]["result"] = "fail"
    page = make(found)
    assert "- 1 build failed: two" in page
    assert "Failed tests alone do not make a build red" in page
    found["fail_on_findings"] = "true"
    assert "Failed tests alone" not in make(found)


def test_report_only_shows_results_and_judges_nothing(make):
    points = [{"kind": "build-failed", "level": "fail", "text": "1 build failed: two"}]
    found = comparison("one", "two", result="fail", points=points)
    found["builds"][1]["result"] = "fail"
    page = make(found, report_only="true")
    assert "FAIL" not in page and "1 build failed" not in page and "❌ fail |" not in page
    assert "**Complete: all tests of these builds ran to the end.**" in page
    assert "| run | complete | complete |" in page and "do not make a build red" not in page
    found["incomplete"] = found["builds"][1]["incomplete"] = True
    page = make(found, report_only="true")
    assert "❌ **INCOMPLETE**" in page and "| run | complete | ❌ incomplete |" in page
    assert "Complete: all" not in page


def test_the_page_says_what_was_tested(make):
    """Workers, known answers and the profile: people ask for it."""
    found = comparison("one", "two")
    facts = {"workers": 3, "profile": "full", "checker": "0.5.2", "selection": {"marker": None}}
    for one in found["builds"]:
        one["facts"] = dict(facts)
    libraries = {name: {"name": "OpenSSL", "version": "3.5"} for name in ("one", "two")}
    page = make(found, libraries=libraries)
    told = "all tests · known answers: acvp, wycheproof · 3 workers · behaviour profile: full"
    assert f"How it was tested: {told} · pkcs11-check 0.5.2" in page
    chosen = {"marker": "smoke", "match": "a|b", "skip_slow": True}
    found["builds"][1]["facts"] |= {"selection": chosen, "profile": "off"}
    page = make(found, libraries=libraries)
    assert "How it was tested:" not in page
    assert (
        f"| how it was tested | {told} · pkcs11-check 0.5.2 | only marker smoke, match a\\|b"
        in page
    )
    assert "without slow tests · known answers: acvp, wycheproof · 3 workers · no" in page


def test_each_build_says_how_much_of_the_api_was_used(make, tmp_path):
    """The calls are rounded: some tests work for a fixed time, so each run has another number."""
    libraries = {name: {"name": "OpenSSL", "version": "3.5"} for name in ("one", "two")}
    found = comparison("one", "two")
    assert "API" not in make(found)
    make(found, libraries=libraries)
    profile = tmp_path / "downloads/report-one/profile"
    profile.mkdir()
    counted = {"call_counters": {"total_calls": 18929}}
    (profile / "results.json").write_text(json.dumps(counted), encoding="utf-8")
    page = make(found, libraries=libraries)
    assert "| API functions used | 77 of 104 | 77 of 104 |" in page
    assert "| API calls | about 640,000 | about 620,000 |" in page


def test_an_expected_build_without_a_report_has_no_column(make):
    page = make(comparison("one", "two", result="fail"), expected='["nss", "two", "one"]')
    assert "| | two | one |" in page


def test_text_of_a_module_is_only_text(make):
    bad = "<img src=x> | **bold** [link](http://x) `code` @someone\n# title"
    row = difference(
        None, ["a.py::one"], [], "A <b> family", one="passed", two=("failed", {"text": bad})
    )
    page = make(comparison("one", "two", differences=[row]))
    assert "<img" not in page and "**bold**" not in page and "[link](" not in page
    assert "\n# title" not in page and "@someone" not in page.replace("\\@", "")
    assert "A &lt;b&gt; family" in page


def test_problems_of_all_builds_are_named_too(make):
    found = {
        "outcome": "failed",
        "function": "C_Verify",
        "answer": "CKR_OK",
        "mechanisms": ["CKM_ECDSA"],
        "text": "accepted a forged signature",
        "tests": 2,
        "examples": ["a.py::forged[x]"],
    }
    page = make(comparison("one", "two", findings=[found]))
    assert "<b>Failures that all builds have</b> · 1" in page
    assert "`page.md` of the full report" in page
    assert "| `ECDSA` | ❌ accepted a forged signature | 2 | `a.py::forged` |" in page


def test_what_the_profile_measured_is_an_open_table(make):
    def measured(what, mechanism, one, two):
        row = difference(what, [], [mechanism], one=one, two=two)
        return {**row, "source": "profile", "tests": None}

    refused = {"answers": ["CKR_ARGUMENTS_BAD"]}
    found = comparison(
        "one",
        "two",
        differences=[
            measured("encrypt", "RSA_PKCS_OAEP", ("right, some refused", refused), "right"),
            measured("64 bits", "DES_ECB", ("refused", {}), "worked, not checked"),
            measured("wrap", "AES_CBC", "wrong", "right"),
        ],
    )
    found["comparison"]["facts"] = [
        difference("Interfaces", [], [], one="none", two="PKCS#11 3.2"),
        difference("key size", [], ["AES_CBC"], one="16 bytes", two="32 bytes"),
    ]
    page = make(found)
    rows = [
        "| mechanism | operation | one | two |",
        "| `AES_CBC` | wrap | ❌ wrong | ✅ right |",
        "| `DES_ECB` | 64 bits | ⛔ refused | ➖ worked, not checked |",
        "| `RSA_PKCS_OAEP` | encrypt | ☑️ right, some refused<br>`CKR_ARGUMENTS_BAD` | ✅ right |",
        "| Interfaces | none | PKCS\\#11 3.2 |",
        "| `AES_CBC` · key size | 16 bytes | 32 bytes |",
    ]
    places = [page.index(row) for row in rows]
    assert places == sorted(places)
    assert "<details" not in page


def test_mechanisms_and_tests_of_only_some_builds(make):
    found = comparison(
        "one",
        "two",
        offered_by=[{"builds": ["two"], "mechanisms": ["CKM_ML_KEM", "CKM_ML_DSA"]}],
        only_some=[{"builds": ["two"], "tests": ["a.py::x"] * 1054}],
    )
    page = make(found)
    assert "| two | 2 | `ML_DSA`, `ML_KEM` |" in page
    assert "1,054 tests exist only with two" in page


def test_full_opens_all_parts(make):
    row = difference(None, [ECDSA.format(1)], ["ECDSA"], one="passed", two="failed", three="passed")
    found = comparison("one", "two", "three", differences=[row])
    assert "<details open>" not in make(found)
    assert "<details>" not in make(found, summary="full")


@pytest.mark.parametrize("found", [{"result": "fail"}, {"builds": [], "comparison": None}, []])
def test_without_builds_the_page_of_the_checker_stays(make, found):
    assert make(found) == "of the checker\n"


def test_the_compare_action_shows_this_page(world):
    github = world.push(world.commit())
    for name in ("one", "two"):
        world.check(github, inputs={"id": name, "save-baseline": "false"})
    row = difference(None, [ECDSA.format(1)], ["ECDSA"], one="passed", two="failed")
    told = json.dumps(comparison("one", "two", differences=[row]))
    for given, seen in ((told, "| what | two | one | tests |"), ("{}", "# CI PASS")):
        job = world.job(github, name="compare", STANDIN_COMPARISON=given)
        inputs = {"checker": "installed", "artifacts": "pkcs11-*", "expected": '["two", "one"]'}
        result = job.run(COMPARE, inputs, "__p11lab_check_compare")
        assert result.success, result.log
        assert seen in result.summary


def test_the_compare_action_can_be_report_only(world):
    github = world.push(world.commit())
    for name in ("one", "two"):
        world.check(github, inputs={"id": name, "save-baseline": "false"}, STANDIN_RESULT="fail")
    inputs = {"checker": "installed", "artifacts": "pkcs11-*", "report-only": "true"}
    told = json.dumps(comparison("one", "two", result="fail"))
    job = world.job(github, name="compare", STANDIN_COMPARISON=told)
    result = job.run(COMPARE, inputs, "__p11lab_check_compare")
    assert result.success, result.log
    assert result.outputs["result"] == "fail"
    assert "**Complete: all tests" in result.summary and "FAIL" not in result.summary
    assert "failure" not in result.steps.values()
    job = world.job(github, name="compare")
    missing = inputs | {"expected": '["one", "two", "three"]', "jobs-result": "failure"}
    assert job.run(COMPARE, missing, "__p11lab_check_compare").outputs["result"] == "fail"
