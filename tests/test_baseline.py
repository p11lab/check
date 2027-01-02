"""Earlier reports: which revision is meant, whether its report is there, and who saves it."""

import pytest

from conftest import ZERO

BASE = {"baseline": "base"}


def saved(result):
    return [key for what, key in result.caches if what == "saved"]


def last(world):
    return world.calls()[-1]["options"]


def test_a_pull_request_is_compared_with_the_exact_base(world):
    base = world.commit()
    pushed = world.check(world.push(base))
    assert len(saved(pushed)) == 1
    result = world.check(world.pull_request(world.commit(), base), inputs=BASE)
    assert result.outputs["baseline-status"] == "compared", result.summary
    assert f"against main@{base[:7]}" in result.summary
    assert not saved(result)


def test_a_neighbour_never_stands_in(world):
    world.check(world.push(world.commit()))
    base = world.commit()
    world.check(world.push(world.commit()))
    result = world.check(world.pull_request(world.commit(), base), inputs=BASE)
    assert result.success
    assert result.outputs["baseline-status"] == "missing"
    assert f"NOT COMPARED · main@{base[:7]} · no saved report" in result.summary


def test_base_of_a_push_and_of_a_merge_queue(world):
    first = world.commit()
    world.check(world.push(first))
    second = world.commit()
    result = world.check(world.push(second, before=first), inputs=BASE)
    assert result.outputs["baseline-status"] == "compared"
    queue = {"base_sha": second, "base_ref": "refs/heads/main"}
    github = world.event("merge_group", world.commit(), ref_name="queue/main", merge_group=queue)
    result = world.check(github, inputs=BASE)
    assert result.outputs["baseline-status"] == "compared"
    assert f"against main@{second[:7]}" in result.summary


@pytest.mark.parametrize(("name", "event"), [("push", {"before": ZERO}), ("schedule", {})])
def test_an_event_without_a_base_says_so(world, name, event):
    result = world.check(world.event(name, world.commit(), **event), inputs=BASE)
    assert result.success
    assert "has no base" in result.summary


def test_a_strict_baseline_does_not_lock_itself_out(world):
    strict = BASE | {"require-baseline": "true"}
    first = world.commit()
    result = world.check(world.push(first), inputs=strict)
    assert not result.success
    assert len(saved(result)) == 1
    result = world.check(world.push(world.commit(), before=first), inputs=strict)
    assert result.success, result.summary


@pytest.mark.parametrize(
    ("event", "settings", "expected"),
    [
        ({}, {}, 1),
        ({"ref_name": "v1.0.0", "ref_type": "tag"}, {}, 1),
        ({"ref_name": "feature"}, {}, 0),
        ({"ref_name": "1.x"}, {"inputs": {"save-baseline": "true"}}, 1),
        ({}, {"inputs": {"save-baseline": "false"}}, 0),
        ({}, {"STANDIN_RESULT": "error"}, 0),
    ],
)
def test_who_saves_a_baseline(world, event, settings, expected):
    result = world.check(world.push(world.commit(), **event), **settings)
    assert len(saved(result)) == expected


# Names of revisions


def resolve(world, github, reference):
    world.check(github, inputs={"baseline": reference, "since": reference})
    options = last(world)
    assert options["baseline_sha"] == options["since_sha"]
    assert options["baseline_name"] == options["since_name"]
    return options["baseline_sha"], options["baseline_name"], options["baseline_missing"]


def test_the_newest_release_by_number(world):
    world.commit("1.9.0")
    ten = world.commit("v1.10.0")
    world.commit("v1.11.0-rc1", "nightly")
    github = world.push(world.commit())
    assert resolve(world, github, "release")[:2] == (ten, "v1.10.0")


def test_a_release_is_never_the_tested_revision(world):
    old = world.commit("v1.0.0")
    github = world.push(world.commit("v1.1.0"))
    assert resolve(world, github, "release")[:2] == (old, "v1.0.0")


def test_a_tag_is_compared_with_an_older_release_only(world):
    old = world.commit("v1.1.0")
    new = world.commit("v1.1.1")
    world.commit("v2.0.0")
    world.git("checkout", "--quiet", "v1.1.1")
    assert resolve(world, world.tag(new, "v1.1.1"), "release")[:2] == (old, "v1.1.0")


def test_a_line_of_releases_and_other_branches(world):
    start = world.commit("v3.5.0")
    world.git("checkout", "--quiet", "-b", "3.5")
    fix = world.commit("v3.5.1")
    world.git("checkout", "--quiet", "main")
    four = world.commit("v4.0.0", "v3.50.0")
    github = world.push(world.commit())
    assert start != fix
    assert resolve(world, github, "release:3.5.x")[:2] == (fix, "v3.5.1")
    assert resolve(world, github, "release:3.5")[:2] == (fix, "v3.5.1")
    assert resolve(world, github, "release")[:2] == (four, "v4.0.0")
    assert "no earlier release" in resolve(world, github, "release:5.x")[2]
    assert "release:latest" in resolve(world, github, "release:latest")[2]


def test_tag_and_branch_give_their_commit(world):
    old = world.commit("odd/name")
    world.git("update-ref", "refs/remotes/origin/stable", old)
    github = world.push(world.commit())
    assert resolve(world, github, "tag:odd/name")[:2] == (old, "odd/name")
    assert resolve(world, github, "branch:stable")[:2] == (old, "stable")
    assert "tag none is not in this checkout" in resolve(world, github, "tag:none")[2]


def test_the_tested_revision_is_not_its_own_baseline(world):
    sha = world.commit("v1.0.0")
    world.git("update-ref", "refs/remotes/origin/main", sha)
    for reference in ("branch:main", "tag:v1.0.0"):
        assert "is the tested revision" in resolve(world, world.push(sha), reference)[2]


@pytest.mark.parametrize("reference", ["release", "branch:stable", "tag:v1.0.0"])
def test_a_shallow_clone_is_the_reason_with_its_remedy(world, reference):
    world.commit("v1.0.0")
    sha = world.commit()
    full = world.workspace.rename(world.workspace.parent / "full")
    world.git(
        "clone", "--quiet", "--depth=1", "--no-tags", full.as_uri(), world.workspace, folder="."
    )
    missing = resolve(world, world.push(sha), reference)[2]
    assert "shallow" in missing and "fetch-depth: 0" in missing


def test_a_checkout_of_another_user_is_still_read(world):
    """In a container the checkout belongs to the user of the runner."""
    old = world.commit("v1.0.0")
    github = world.push(world.commit())
    world.check(github, inputs={"baseline": "release"}, GIT_TEST_ASSUME_DIFFERENT_OWNER="1")
    assert last(world)["baseline_sha"] == old


# Folders


def test_keywords_win_over_folders_of_the_same_name(world):
    old = world.commit("v1.0.0")
    result = world.check(world.push(old), inputs={"id": "old"})
    for name in ("release", "base"):
        (world.workspace / name).mkdir()
        (world.workspace / name / "ci.json").write_text('{"provenance": {"sha": "other"}}')
    github = world.push(world.commit())
    assert resolve(world, github, "release")[0] == old
    world.check(github, inputs={"baseline": "./release"})
    assert last(world)["baseline"] == last(world)["baseline_name"] == "release"
    assert last(world)["baseline_sha"] is None
    assert result.success


def test_a_folder_that_is_not_there_is_the_reason(world):
    result = world.check(world.push(world.commit()), inputs={"since": "main"})
    assert result.success
    assert "there is no folder main" in result.summary
    assert "branch:NAME" in result.summary


# One baseline for each check


def test_legs_of_a_matrix_do_not_share_a_baseline(world):
    base = world.commit()
    world.check(world.push(base), matrix={"backend": "openssl"})
    github = world.pull_request(world.commit(), base)
    other = world.check(github, matrix={"backend": "botan"}, inputs=BASE)
    same = world.check(github, matrix={"backend": "openssl"}, inputs=BASE)
    assert other.outputs["baseline-status"] == "missing"
    assert same.outputs["baseline-status"] == "compared"


def test_legs_with_the_same_id_do_not_share_a_baseline(world):
    base = world.commit()
    named = {"id": "linux"}
    world.check(world.push(base), matrix={"openssl": "3.5"}, inputs=named)
    github = world.pull_request(world.commit(), base)
    result = world.check(github, matrix={"openssl": "4.0"}, inputs=BASE | named)
    assert result.outputs["baseline-status"] == "missing"


@pytest.mark.parametrize("other", [{"module": "./module.so"}, {"slot": "1"}, {"marker": "smoke"}])
def test_another_module_slot_or_selection_is_another_check(world, other):
    base = world.commit()
    world.check(world.push(base))
    result = world.check(world.pull_request(world.commit(), base), inputs=BASE | other)
    assert result.outputs["baseline-status"] == "missing"


def test_a_pin_in_a_uri_is_not_in_the_cache_key(world):
    github = world.push(world.commit())
    keys = [
        saved(world.check(github, inputs={"slot": "", "uri": f"pkcs11:token=lab?pin-value={pin}"}))
        for pin in ("1234", "5678")
    ]
    assert len({*keys[0], *keys[1]}) == 1


def test_an_id_stands_for_module_slot_and_workflow(world):
    base = world.commit()
    world.check(world.push(base), inputs={"id": "linux"}, name="nightly")
    other = BASE | {"id": "linux", "module": "./module.so", "slot": "1"}
    result = world.check(world.pull_request(world.commit(), base), inputs=other)
    assert result.outputs["baseline-status"] == "compared"


def test_another_version_of_the_checker_is_another_check(world):
    base = world.commit()
    result = world.check(world.push(base), STANDIN_VERSION="0.5.3")
    assert "0.5.3" in saved(result)[0]
    result = world.check(world.pull_request(world.commit(), base), inputs=BASE)
    assert result.outputs["baseline-status"] == "missing"


def test_baseline_and_since_can_be_the_same_revision(world):
    base = world.commit("v1.0.0")
    world.check(world.push(base))
    both = {"baseline": "base", "since": "release"}
    result = world.check(world.pull_request(world.commit(), base), inputs=both)
    assert result.outputs["baseline-status"] == result.outputs["since-status"] == "compared"
    assert len(result.caches) == 1
    options = last(world)
    assert (options["baseline_name"], options["since_name"]) == ("main", "v1.0.0")
