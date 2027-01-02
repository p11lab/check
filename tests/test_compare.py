"""The compare action: saved folders, the artifacts of a matrix, and a second attempt."""

import shutil

from conftest import COMPARE


def legs(world, *names, **environment):
    github = world.push(world.commit())
    for name in names:
        world.check(github, inputs={"id": name, "save-baseline": "false"}, **environment)
    return github


def compare(world, github, **inputs):
    job = world.job(github, name="compare")
    inputs = {name.replace("_", "-"): value for name, value in inputs.items()}
    return job.run(COMPARE, {"checker": "installed"} | inputs, "__p11lab_check_compare")


def options(world):
    return world.calls("compare")[-1]["options"]


def test_the_reports_of_a_matrix(world):
    github = legs(world, "openssl", "botan")
    result = compare(
        world,
        github,
        artifacts="pkcs11-*",
        expected='["openssl", "botan"]',
        jobs_result="success",
    )
    assert result.success, result.log
    assert result.outputs["result"] == "pass"
    assert (world.artifacts / "p11lab-compare-compare" / "page.md").is_file()
    assert "# CI PASS" in result.summary


def test_deviations_in_a_comparison_are_shown_too(world):
    github = legs(world, "openssl", "botan")
    job = world.job(github, name="compare", STANDIN_DEVIATIONS="3")
    inputs = {"checker": "installed", "artifacts": "pkcs11-*"}
    result = job.run(COMPARE, inputs, "__p11lab_check_compare")
    assert result.success and result.outputs["review"] == "true"
    assert "::warning title=PKCS #11::CI PASS - REVIEW" in result.log


def test_a_single_report_has_no_folder_of_its_own(world):
    github = legs(world, "openssl")
    result = compare(world, github, artifacts="pkcs11-*", expected='["openssl"]')
    assert result.success, result.log


def test_a_missing_leg_fails(world):
    github = legs(world, "openssl", "botan")
    result = compare(world, github, artifacts="pkcs11-*", expected='["openssl", "botan", "nss"]')
    assert not result.success
    assert result.outputs["result"] == "fail"
    assert (world.artifacts / "p11lab-compare-compare" / "page.md").is_file()


def test_a_second_attempt_ignores_its_own_earlier_report(world):
    github = legs(world, "openssl", "botan", STANDIN_RESULT="fail")
    for name in ("", "pkcs11-everything"):
        first = {"artifacts": "p*", "expected": '["openssl", "botan"]', "artifact_name": name}
        assert not compare(world, github, **first).success
    for name in ("openssl", "botan"):
        world.check(github, inputs={"id": name, "save-baseline": "false"})
    result = compare(world, github, artifacts="p*", expected='["openssl", "botan"]')
    assert result.success, result.log


def test_a_report_without_an_end_is_not_left_out(world):
    """A job that was killed can leave one. Without ``expected`` nothing else would notice it."""
    github = legs(world, "openssl", "botan")
    (world.artifacts / "pkcs11-check-botan" / "outputs.txt").unlink()
    compare(world, github, artifacts="pkcs11-*")
    given = [report.rsplit("/", 1)[1] for report in options(world)["reports"]]
    assert given == ["pkcs11-check-botan", "pkcs11-check-openssl"]


def saved(world, *names):
    legs(world, *names)
    for name in names:
        shutil.copytree(world.artifacts / f"pkcs11-check-{name}", world.workspace / name)


def test_saved_folders(world):
    saved(world, "one", "two")
    result = compare(world, world.push(world.commit()), reports="one\r\n\n  \ntwo\n")
    assert result.success, result.log
    assert options(world)["reports"] == ["one", "two"]


def test_a_saved_folder_with_an_older_one(world):
    saved(world, "one", "old")
    result = compare(
        world,
        world.push(world.commit()),
        reports="one",
        baseline="./old",
        since="gone",
        known_failures="known.toml",
        require_baseline="true",
        fail_on_findings="false",
        summary="full",
    )
    assert result.success, result.log
    given = options(world)
    assert [given["baseline"], given["known_failures"], given["summary"]] == [
        "old",
        "known.toml",
        "full",
    ]
    assert given["require_baseline"] is True and given["fail_on_findings"] == "false"
    assert (given["baseline_name"], given["since_name"]) == ("old", "gone")
    assert given["since"] is None and "there is no folder gone" in given["since_missing"]


def test_a_failed_download_is_not_overlooked(world, monkeypatch):
    from composite import Call

    github = legs(world, "openssl", "botan")
    download = Call.actions_download_artifact
    monkeypatch.setattr(
        Call, "actions_download_artifact", lambda *given: download(*given) and False
    )
    result = compare(world, github, artifacts="pkcs11-*", jobs_result="success")
    assert not result.success
    assert options(world)["jobs_result"] == "artifact-download-failed"


def test_what_to_compare_has_to_be_clear(world):
    github = world.push(world.commit())
    for inputs, words in (
        ({}, "set reports or artifacts"),
        ({"reports": "a", "artifacts": "b"}, "set reports or artifacts"),
        ({"artifacts": "pkcs11-*"}, "no artifact of this run matches pkcs11-*"),
        ({"reports": "a", "require_baseline": "1"}, "require-baseline must be true or false"),
    ):
        result = compare(world, github, **inputs)
        assert not result.success
        assert words in result.summary
        assert result.outputs["result"] == "error"
    assert not world.calls("compare")


def test_the_note_of_a_collection_names_the_builds_and_no_failed_one(world):
    """ "3 builds failed" beside a green job is not what the reader sees on the page."""
    github = legs(world, "openssl", "botan")
    headline = "CI FAIL - 2 of 2 builds complete - 1 build failed: botan - 5 failures in 2 builds"
    job = world.job(github, name="compare", STANDIN_RESULT="fail", STANDIN_HEADLINE=headline)
    inputs = {"checker": "installed", "artifacts": "pkcs11-*", "report-only": "true"}
    result = job.run(COMPARE, inputs, "__p11lab_check_compare")
    assert result.success, result.log
    assert (
        "::notice title=PKCS #11::Complete: 2 of 2 builds. See the page of this run" in result.log
    )
