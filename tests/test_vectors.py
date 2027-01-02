"""Known-answer vectors: fetched once for each selection, and checked when they come back."""

import pytest

from composite import Call
from test_baseline import saved


def vectors(world, github, sources="wycheproof, cctv", **settings):
    result = world.check(
        github, inputs={"fetch-data": sources, "save-baseline": "false"}, **settings
    )
    fetched = result.log.partition("fetched:")[2].splitlines()[0].split()
    return result, fetched


def test_vectors_are_fetched_once_and_then_restored(world):
    github = world.push(world.commit())
    first, fetched = vectors(world, github)
    assert fetched == ["cctv", "wycheproof"]
    assert len(saved(first)) == 1
    second, fetched = vectors(world, world.pull_request(world.commit(), github["sha"]))
    assert fetched == []
    assert second.success and not saved(second)


@pytest.mark.parametrize("sooner", [True, False])
def test_what_another_job_has_saved_is_not_saved_again(world, monkeypatch, sooner):
    """The jobs of a matrix start together, so each fetches, and only one can save."""
    run = Call.run_script

    def beside_another_job(self, number, step, outputs):
        if step["name"] == "Run pkcs11-check" and sooner:
            key = self.context["steps"]["checker"]["outputs"]["vectors-key"]
            path = self.context["steps"]["prepare"]["outputs"]["vectors-dir"]
            self.cached({"key": key, "path": path}).mkdir()
        return run(self, number, step, outputs)

    monkeypatch.setattr(Call, "run_script", beside_another_job)
    result, fetched = vectors(world, world.push(world.commit()))
    assert result.success and fetched == ["cctv", "wycheproof"]
    assert result.steps["Save the test vectors"] == ("skipped" if sooner else "success")


def test_each_selection_has_its_own_snapshot(world):
    github = world.push(world.commit())
    keys = {saved(vectors(world, github, sources)[0])[0] for sources in ("all", "acvp", "cctv")}
    assert len(keys) == 3


def test_a_damaged_snapshot_is_fetched_again(world):
    github = world.push(world.commit())
    vectors(world, github)
    for path in world.cache.rglob("good"):
        path.unlink()
    result, fetched = vectors(world, github)
    assert result.success, result.log
    assert fetched == ["cctv", "wycheproof"]


def test_a_pull_request_and_a_run_without_a_result_save_nothing(world):
    sha = world.commit()
    assert not saved(vectors(world, world.pull_request(sha, sha))[0])
    assert not saved(vectors(world, world.push(sha), STANDIN_RESULT="error")[0])


def test_an_own_folder_is_used_as_it_is(world):
    (world.workspace / "kat").mkdir()
    world.check(world.push(world.commit()), inputs={"data-dir": "kat", "save-baseline": "false"})
    assert world.calls()[0]["options"]["data_dir"] == "kat"
    assert not world.calls("fetch-data")
