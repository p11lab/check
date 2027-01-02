"""One run of the check action: inputs, results, errors of the set-up, and an interrupted job."""

import os
import re
import shutil
from pathlib import Path

import pytest

from composite import load
from conftest import CHECK, COMPARE, STANDIN

PARTS = ("", "_name", "_sha", "_missing")
REPORT = {
    "known-failures.toml",
    "ci.json",
    "log.txt",
    "outputs.txt",
    "page.md",
    "report.jsonl",
    "results.json",
    "summary.md",
}


def artifact(world, name="pkcs11-check-test"):
    return {path.name for path in (world.artifacts / name).iterdir()}


def test_a_good_run_gives_outputs_summary_and_artifact(world):
    result = world.check(world.push(world.commit()))
    assert result.success, result.log
    assert result.outputs["result"] == "pass"
    assert result.outputs["incomplete"] == "false"
    assert result.outputs["regressions"] == "0"
    for name in ("passed", "failed", "crashed", "timeout", "skipped", "xfailed", "error", "total"):
        assert result.outputs[name] == "1"
    assert result.outputs["baseline-status"] == "none"
    assert artifact(world) == REPORT
    assert "# CI PASS" in result.summary
    assert result.outputs["artifact-url"] in result.summary


@pytest.mark.parametrize("verdict", ["fail", "error"])
def test_a_bad_result_fails_the_step_after_the_report_is_published(world, verdict):
    result = world.check(world.push(world.commit()), STANDIN_RESULT=verdict)
    assert not result.success
    assert result.outputs["result"] == verdict
    assert "page.md" in artifact(world)
    assert "# CI FAIL" in result.summary


@pytest.mark.parametrize("findings", ["auto", "true", "false"])
def test_a_green_run_with_deviations_says_so(world, findings):
    """Nobody opens the page of a green run, so GitHub shows a warning beside it."""
    inputs = {"fail-on-findings": findings}
    result = world.check(world.push(world.commit()), inputs=inputs, STANDIN_DEVIATIONS="12413")
    assert result.success, result.log
    assert result.outputs["result"] == "pass" and result.outputs["review"] == "true"
    assert result.outputs["failed"] == "0" and result.outputs["xfailed"] == "12413"
    warning = "::warning title=PKCS #11::CI PASS - REVIEW · 100%25 new: 12413 deviations"
    assert warning in result.log and "::error" not in result.log


def test_a_run_with_nothing_to_look_at_is_quiet(world):
    result = world.check(world.push(world.commit()))
    assert result.outputs["review"] == "false"
    assert "::warning" not in result.log and "::error" not in result.log


def test_a_red_run_has_an_error_and_no_warning(world):
    github = world.push(world.commit())
    result = world.check(github, STANDIN_RESULT="fail", STANDIN_DEVIATIONS="3")
    assert result.outputs["review"] == "false"
    assert "::error title=PKCS #11::CI FAIL" in result.log and "::warning" not in result.log


def test_report_only_is_green_when_the_run_is_complete(world):
    """The job collects. Its findings are there, but they are judged somewhere else."""
    inputs = {"report-only": "true"}
    result = world.check(world.push(world.commit()), inputs=inputs, STANDIN_RESULT="fail")
    assert result.success, result.log
    assert result.outputs["result"] == "fail"
    assert "::notice title=PKCS #11::Complete. To look at: test" in result.log
    # A step that fails has a red note of GitHub beside the run, also if the job goes on.
    assert "failure" not in result.steps.values()
    assert "::error" not in result.log and "::warning" not in result.log
    assert "page.md" in artifact(world)
    quiet = world.check(world.push(world.commit()), inputs=inputs)
    assert quiet.success and "::notice" not in quiet.log


def test_the_page_of_a_collection_says_complete_and_blocks_nothing(world):
    """ "CI FAIL" on the page of a green job would leave the reader with two answers."""
    settings = {"STANDIN_RESULT": "fail", "STANDIN_PAGE": "- **blocks**: 1 test crashed"}
    sha = world.commit()
    result = world.check(world.push(sha), inputs={"report-only": "true"}, **settings)
    assert result.summary.startswith("# Complete - ") and "CI FAIL" not in result.summary
    assert "- to look at: 1 test crashed" in result.summary and "blocks" not in result.summary
    strict = world.check(world.push(sha), **settings)
    assert strict.summary.startswith("# CI FAIL") and "**blocks**" in strict.summary


def test_only_families_with_something_wrong_or_refused_are_open(world):
    page = [
        "<details><summary>Module and token</summary>",
        "<details><summary>Mechanisms</summary>",
        "<details><summary><b>AES</b> · 11 · ✅ 20 ❌ 1 · 6 with failed tests</summary>",
        "<details><summary><b>RSA</b> · 25 · ✅ 51 ☑️ 4 · 2 with failed tests</summary>",
        "<details><summary><b>DES and 3DES</b> · 14 · ✅ 12 ⛔ 16</summary>",
        "<details><summary><b>Digests</b> · 10 · ✅ 10</summary>",
    ]
    result = world.check(world.push(world.commit()), STANDIN_PAGE="\n".join(page))
    lines = [line for line in result.summary.splitlines() if line.startswith("<details")]
    assert [line.startswith("<details open>") for line in lines] == [
        False,
        True,
        True,
        False,
        True,
        False,
    ]
    assert [line.replace("<details open>", "<details>") for line in lines] == page


@pytest.mark.parametrize("broken", [{"STANDIN_DIES": "1"}, {"STANDIN_RESULT": "error"}])
def test_report_only_is_red_without_a_result(world, broken):
    result = world.check(world.push(world.commit()), inputs={"report-only": "true"}, **broken)
    assert not result.success
    assert "::error" in result.log


def test_report_only_is_red_after_an_incomplete_run(world):
    sha = world.commit()
    inputs = {"report-only": "true"}
    settings = {"cancel_after": "running tests", "STANDIN_SECONDS": "60"}
    result = world.check(world.push(sha), inputs=inputs, **settings)
    assert result.outputs["incomplete"] == "true"
    assert not result.success and "::error title=PKCS #11" in result.log


@pytest.mark.parametrize(
    ("inputs", "reason"),
    [
        ({"report-only": "yes"}, "report-only must be true or false"),
        ({"report-only": "true", "require-baseline": "true"}, "cannot both be true"),
    ],
)
def test_report_only_with_a_wrong_value_is_an_error(world, inputs, reason):
    result = world.check(world.push(world.commit()), inputs=inputs)
    assert not result.success and reason in result.outputs["headline"]
    assert not world.calls()


def test_each_input_reaches_the_checker_as_its_option(world):
    (world.workspace / "workers.toml").touch()
    given = {
        "worker-config": "workers.toml",
        "workers": "3",
        "profile": "full",
        "marker": "not (slow or fuzz)",
        "match": "-k like",
        "interface": "3.0",
        "timeout": "300",
        "time-factor": "2.5",
        "known-failures": "known failures.toml",
        "fail-on-findings": "true",
        "summary": "full",
        "id": "linux-openssl",
        "crypto-backend": "OpenSSL 3.5.10",
        "backend-family": "openssl",
        "build": "db",
    }
    flags = ("destructive", "skip-slow", "require-baseline")
    world.check(world.push(world.commit()), inputs=given | dict.fromkeys(flags, "true"))
    options = world.calls()[0]["options"]
    for name, value in given.items():
        assert str(options[name.replace("-", "_")]) == value
    assert all(options[name.replace("-", "_")] is True for name in flags)
    assert options["slot"] is options["uri"] is options["data_dir"] is None
    assert Path(world.calls()[0]["folder"]) == world.workspace


def test_the_tested_revision_is_the_checkout_or_the_given_one(world):
    first, second = world.commit(), world.commit()
    world.check(world.pull_request(second, base=first, head=first))
    world.check(world.pull_request(second, base=first, head=second))
    world.check(world.push(second), inputs={"sha": first.upper()})
    asked = [(call["options"]["sha"], call["options"]["ref_kind"]) for call in world.calls()]
    assert asked == [(second, "merge"), (second, "head"), (first, "head")]


# PIN


def git_of_another_user(world, *, reads):
    """A git before 2.38 in a container: the checkout has another owner, and -c does not help."""
    folder = world.temp.parent / "old-git"
    folder.mkdir()
    real = shutil.which("git")
    program = folder / "git"
    drop = 'if [[ "$1" == -c && "$2" == safe.directory=* ]]; then shift 2; fi\n'
    answer = f'exec "{real}" "$@"\n' if reads else "exit 128\n"
    program.write_text(
        f"#!/usr/bin/env bash\nexport GIT_TEST_ASSUME_DIFFERENT_OWNER=1\n{drop}{answer}"
    )
    program.chmod(0o755)
    return [folder, os.environ["PATH"]]


def test_the_checkout_of_another_user_is_read_by_an_old_git(world):
    built, event = world.commit(), world.commit()
    world.git("checkout", "--quiet", built)
    result = world.check(world.push(event), path=git_of_another_user(world, reads=True))
    assert result.success, result.log
    assert world.calls()[0]["options"]["sha"] == built


def test_a_checkout_that_git_cannot_read_is_named(world):
    """The commit of the event can be another one, so the report would have a wrong name."""
    event = world.push(world.commit())
    path = git_of_another_user(world, reads=False)
    result = world.check(event, path=path)
    assert not result.success and not world.calls()
    assert "git cannot read the checkout" in result.outputs["headline"]
    assert world.check(event, path=path, inputs={"sha": "a" * 40, "id": "given"}).success


def test_an_empty_pin_leaves_that_of_the_caller_alone(world):
    world.check(world.push(world.commit()), P11TEST_PIN="from-job", P11TEST_SO_PIN="so-from-job")
    assert world.calls()[0]["pin"] == "from-job"
    assert world.calls()[0]["so_pin"] == "so-from-job"


def test_a_pin_is_only_in_the_environment_of_the_checker(world):
    pins = {"pin": "user-secret", "so-pin": "so-secret"}
    result = world.check(world.push(world.commit()), inputs=pins, P11TEST_PIN="from-job")
    call = world.calls()[0]
    assert (call["pin"], call["so_pin"]) == ("user-secret", "so-secret")
    assert "secret" not in " ".join(call["arguments"]) + result.log + result.summary
    assert not [
        name for name in call["environment"] if name.startswith("P11LAB_") and "PIN" in name
    ]
    with_pin = [step for step in load(CHECK)["runs"]["steps"] if "pin }}" in str(step.get("env"))]
    assert len(with_pin) == 1


def test_no_pin_at_all_stays_unset(world):
    world.check(world.push(world.commit()))
    assert world.calls()[0]["pin"] is None


# Errors of the set-up


@pytest.mark.parametrize("name", ["require-baseline", "destructive", "skip-slow"])
def test_yes_or_no_is_true_or_false(world, name):
    result = world.check(world.push(world.commit()), inputs={name: "yes"})
    assert not result.success
    assert f"{name} must be true or false, not 'yes'" in result.log
    assert not world.calls()


def test_an_empty_module_is_named(world):
    result = world.check(world.push(world.commit()), inputs={"module": ""})
    assert not result.success
    assert "module is empty" in result.log
    assert not world.calls()


def test_a_missing_checker_is_named_in_log_and_summary(world):
    tools = farm(world, without=("pkcs11-check", "uv"))
    world.checker = tools
    result = world.check(world.push(world.commit()), path=[tools], inputs={"baseline": "tag:v1"})
    assert not result.success
    assert "::error" in result.log and "no pkcs11-check on PATH" in result.log
    assert "no pkcs11-check on PATH" in result.summary
    assert result.outputs["result"] == "error"
    assert result.outputs["incomplete"] == "true"
    assert Path(result.outputs["report-dir"]).is_dir()


def test_a_checker_without_ci_is_refused_before_any_test(world):
    result = world.check(world.push(world.commit()), STANDIN_OLD="1", STANDIN_VERSION="0.5.1")
    assert not result.success
    assert "pkcs11-check 0.5.1 has no command `ci`" in result.log
    assert "0.5.2" in result.summary
    assert not world.calls()


def test_an_error_of_the_installation_is_shown(world):
    result = world.check(world.push(world.commit()), inputs={"checker": "./no-such-folder"})
    assert not result.success
    assert "could not install ./no-such-folder" in result.summary
    assert "no-such-folder" in result.log.partition("::error")[0]


def test_a_checker_that_dies_is_never_green(world):
    result = world.check(world.push(world.commit()), STANDIN_DIES="1")
    assert not result.success
    assert result.outputs["result"] == "error"
    assert "ended without a result" in result.summary


def test_the_default_checker_is_the_newest_release_with_the_command():
    for action in (CHECK, COMPARE):
        assert load(action)["inputs"]["checker"]["default"] == "pkcs11-check>=0.5.2,<1"


# The environment of the checker


def farm(world, without):
    """A PATH with the few tools that the action needs, and no others."""
    folder = world.workspace.parent / "tools"
    folder.mkdir()
    tools = [
        "awk",
        "bash",
        "cat",
        "cut",
        "dirname",
        "env",
        "git",
        "mkdir",
        "mktemp",
        "rm",
        "sed",
        "sha256sum",
        "tr",
        "uv",
    ]
    for name in {*tools} - {*without}:
        (folder / name).symlink_to(shutil.which(name))
    return folder


@pytest.mark.skipif(os.name == "nt", reason="links")
def test_neither_jq_nor_python_is_needed(world):
    tools = farm(world, without=())
    result = world.check(world.push(world.commit()), path=[tools], inputs={"fetch-data": "all"})
    assert result.success, result.log


def test_windows_line_ends_of_the_checker_change_nothing(world):
    sha = world.commit()
    result = world.check(world.push(sha), inputs={"fetch-data": "all"}, STANDIN_CRLF="1")
    assert result.success, result.log
    assert result.outputs["result"] == "pass"
    assert len(result.caches) == 3
    assert not [key for _, key in result.caches if re.search(r"\s", key)]


def test_nothing_of_the_checkout_replaces_the_modules_of_the_checker(world):
    for name in ("json", "argparse", "typer", "secrets", "pkcs11_check"):
        (world.workspace / f"{name}.py").write_text("raise SystemExit('code of the checkout')")
    (world.workspace / "uv.toml").write_text("no-index = true\nno-build = true\n")
    (world.workspace / ".python-version").write_text("2.7\n")
    job = world.job(world.push(world.commit()), PYTHONPATH=str(world.workspace))
    result = job.run(CHECK, {"checker": str(STANDIN), "module": "module.so"})
    assert result.success, result.log
    call = world.calls()[0]
    assert not [path for path in call["modules"] if path.startswith(str(world.workspace))]
    assert call["safe_path"]
    assert "PYTHONPATH" not in call["environment"]


@pytest.mark.skipif(os.name == "nt", reason="the stand-in for uv is a shell script")
def test_the_checker_has_a_python_with_its_openssl_inside(world):
    """The Python of the system loads libcrypto.so.3, and a module gets that and not its own."""
    folder, log = world.workspace.parent / "first", world.workspace.parent / "uv.log"
    folder.mkdir()
    (folder / "uv").write_text(
        f"#!/bin/sh\necho \"$@\" >> '{log}'\nexec '{shutil.which('uv')}' \"$@\"\n"
    )
    (folder / "uv").chmod(0o755)
    path = [folder, *os.environ["PATH"].split(os.pathsep)]
    job = world.job(world.push(world.commit()), path=path)
    result = job.run(CHECK, {"checker": str(STANDIN), "module": "module.so"})
    assert result.success, result.log
    (install,) = [line for line in log.read_text().splitlines() if line.startswith("tool install")]
    assert "--managed-python --python 3.12" in install


# An interrupted job


@pytest.mark.skipif(os.name == "nt", reason="the runner sends Ctrl+C there")
@pytest.mark.parametrize("only", ["false", "true"])
def test_a_cancelled_job_still_publishes_its_report(world, only):
    sha = world.commit()
    settings = {"cancel_after": "running tests", "STANDIN_SECONDS": "60"}
    result = world.check(world.push(sha), inputs={"report-only": only}, **settings)
    assert not result.success
    assert result.outputs["incomplete"] == "true"
    assert "interrupted" in result.summary
    assert "page.md" in artifact(world)
    assert not [what for what, _ in result.caches if what == "saved"]


@pytest.mark.skipif(os.name == "nt", reason="the runner sends Ctrl+C there")
def test_the_page_of_a_run_that_was_killed_is_made_afterwards(world):
    """The checker had only the time for a short decision. The step "Result" has minutes."""
    sha = world.commit()
    (world.workspace / "known.toml").touch()
    inputs = {
        "known-failures": "known.toml",
        "fail-on-findings": "false",
        "require-baseline": "true",
        "since": "v9",
    }
    settings = {"STANDIN_SECONDS": "60", "STANDIN_KILLED": "1"}
    result = world.check(world.push(sha), inputs=inputs, cancel_after="running tests", **settings)
    assert not result.success
    assert result.outputs["result"] == "fail" and result.outputs["incomplete"] == "true"
    assert "whole page" in result.summary and "whole page" in result.outputs["headline"]
    assert {"page.md", "results.json"} <= set(artifact(world))
    (run,), (again,) = world.calls(), world.calls("compare")
    assert again["options"]["reports"] == [run["options"]["output_dir"]]
    same = ("known_failures", "fail_on_findings", "require_baseline", "summary")
    older = [f"{kind}{part}" for kind in ("baseline", "since") for part in PARTS]
    for name in (*same, *older):
        assert again["options"][name] == run["options"][name], name
    assert not world.check(world.push(sha), STANDIN_RESULT="fail").success
    assert len(world.calls("compare")) == 1, "a whole report is not made twice"


def test_no_summary_if_it_is_switched_off(world):
    result = world.check(world.push(world.commit()), inputs={"summary": "false"})
    assert result.summary == ""
    assert "summary.md" in artifact(world)


# Names


def test_calls_of_one_job_have_their_own_report(world):
    github = world.push(world.commit())
    job = world.job(github)
    inputs = {"checker": "installed", "module": "module.so"}
    for step in ("__p11lab_check", "__p11lab_check_2", "third"):
        assert job.run(CHECK, inputs, step).success
    names = sorted(path.name for path in world.artifacts.iterdir())
    assert names == ["pkcs11-check-test", "pkcs11-check-test-2", "pkcs11-check-test-third"]


def test_the_legs_of_a_matrix_have_readable_names(world):
    github = world.push(world.commit())
    for matrix in ({"backend": "openssl35", "os": "ubuntu-24.04"}, {"backend": "x" * 200}):
        assert world.check(github, matrix=matrix).success
    first, second = (call["options"]["id"] for call in world.calls())
    assert first == "test-backend-openssl35-os-ubuntu-24.04"
    assert second.startswith("test-backend-xxx") and len(second) == 63


def test_a_bad_id_is_refused(world):
    result = world.check(world.push(world.commit()), inputs={"id": "two words"})
    assert not result.success
    assert "id must start with a letter or digit" in result.log
