"""The files as GitHub reads them: both actions, the workflows, the examples and the README."""

import re
import shutil
import subprocess

import pytest
import yaml

from composite import load
from conftest import CHECK, COMPARE, ROOT

EXAMPLES = sorted((ROOT / "examples").glob("*.yml"))
WORKFLOWS = sorted((ROOT / ".github/workflows").glob("*.yml"))
README = (ROOT / "README.md").read_text(encoding="utf-8")
needs_actionlint = pytest.mark.skipif(not shutil.which("actionlint"), reason="no actionlint")


def lint(folder):
    (folder / ".git").mkdir(exist_ok=True)
    return subprocess.run(["actionlint"], cwd=folder, capture_output=True, text=True).stdout


@pytest.fixture
def project(tmp_path):
    """A project that has both actions in its own folders, so that actionlint reads them."""
    for name in ("action.yml", "compare/action.yml"):
        (tmp_path / name).parent.mkdir(exist_ok=True)
        shutil.copy(ROOT / name, tmp_path / name)
    (tmp_path / ".github/workflows").mkdir(parents=True)
    return tmp_path


@needs_actionlint
@pytest.mark.parametrize("path", EXAMPLES + WORKFLOWS, ids=lambda path: path.name)
def test_a_workflow_uses_the_actions_as_they_are(project, path):
    text = path.read_text(encoding="utf-8")
    text = text.replace("p11lab/check/compare@v1", "./compare").replace("p11lab/check@v1", "./")
    assert "uses: ./" in text
    (project / ".github/workflows" / path.name).write_text(text, encoding="utf-8")
    assert lint(project) == ""


@needs_actionlint
@pytest.mark.parametrize("action", [CHECK, COMPARE], ids=["check", "compare"])
def test_the_steps_of_an_action_are_sound(tmp_path, action):
    """actionlint reads only inputs and outputs of an action, so its steps become those of a job."""
    definition = load(action)
    given = {name: {"type": "string"} for name in definition["inputs"]}
    job = {
        "runs-on": "ubuntu-24.04",
        "strategy": {"matrix": {"os": ["one"]}},
        "steps": definition["runs"]["steps"],
        "outputs": {name: value["value"] for name, value in definition["outputs"].items()},
    }
    workflow = {"on": {"workflow_call": {"inputs": given}}, "jobs": {"test": job}}
    folder = tmp_path / ".github/workflows"
    folder.mkdir(parents=True)
    (folder / "steps.yml").write_text(yaml.safe_dump(workflow, sort_keys=False), encoding="utf-8")
    assert lint(tmp_path) == ""


@pytest.mark.parametrize("path", [CHECK / "action.yml", COMPARE / "action.yml", *WORKFLOWS])
def test_other_actions_are_pinned_to_a_commit_with_its_version(path):
    used = re.findall(r"uses: (?!\./)(.+)", path.read_text(encoding="utf-8"))
    assert used
    for line in used:
        assert re.fullmatch(r"[\w.-]+/[\w./-]+@[0-9a-f]{40} # v\d+\.\d+\.\d+", line), line


@pytest.mark.parametrize("action", [CHECK, COMPARE], ids=["check", "compare"])
def test_the_readme_names_each_input_and_output(action):
    definition = load(action)
    for name in [*definition["inputs"], *definition["outputs"]]:
        assert f"`{name}`" in README, name


def test_the_readme_shows_the_first_example_as_it_is():
    assert (ROOT / "examples/one-token.yml").read_text(encoding="utf-8") in README
    for target in re.findall(r"\]\((?!https:)([^)]+)\)", README):
        assert (ROOT / target).is_file(), target


@pytest.mark.skipif(not shutil.which("shellcheck"), reason="no shellcheck")
def test_the_shell_scripts_are_sound():
    scripts = [str(path) for path in sorted(ROOT.glob("*/*.sh"))]
    done = subprocess.run(["shellcheck", "-x", *scripts], cwd=ROOT, capture_output=True, text=True)
    assert done.stdout == ""


def test_the_shell_reads_no_json():
    text = "".join(path.read_text(encoding="utf-8") for path in ROOT.glob("scripts/*.sh"))
    assert not re.search(r"\bjq\b|\.json", text)
