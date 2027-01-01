"""A repository on GitHub in miniature: a checkout, its events, its caches and its artifacts."""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from composite import Job

ROOT = Path(os.environ.get("TEST_ACTION", Path(__file__).parent.parent))
CHECK, COMPARE = ROOT, ROOT / "compare"
STANDIN = Path(__file__).parent / "standin"
ZERO = "0" * 40


@pytest.fixture(scope="session")
def checker(tmp_path_factory):
    """The folder with the two programs of the stand-in, installed once."""
    home = tmp_path_factory.mktemp("checker")
    environment = os.environ | {"UV_TOOL_DIR": str(home), "UV_TOOL_BIN_DIR": str(home / "bin")}
    command = ["uv", "--quiet", "tool", "install", "--no-config", "--python", "3.12", str(STANDIN)]
    subprocess.run(command, env=environment, check=True)
    return home / "bin"


class World:
    def __init__(self, folder, checker):
        self.workspace, self.temp = folder / "work", folder / "temp"
        self.cache, self.artifacts = folder / "cache", folder / "artifacts"
        for path in (self.workspace, self.cache, self.artifacts):
            path.mkdir()
        self.calls_file = folder / "calls.jsonl"
        self.checker = checker
        self.git("init", "--quiet", "--initial-branch=main")
        self.git("config", "user.name", "Test")
        self.git("config", "user.email", "test@example.invalid")
        (self.workspace / "module.so").touch()
        self.git("add", "module.so")

    # The repository

    def git(self, *arguments, folder=None):
        command = ["git", "-C", str(folder or self.workspace), *arguments]
        return subprocess.run(command, check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, *tags):
        self.git("commit", "--quiet", "--allow-empty", "--message", "change")
        for tag in tags:
            self.git("tag", "--annotate", "--message", tag, tag)
        return self.git("rev-parse", "HEAD")

    # The events

    def event(self, name, sha, **event):
        reference = event.pop("ref_name", "main")
        return {
            "event_name": name,
            "sha": sha,
            "ref_name": reference,
            "ref_type": event.pop("ref_type", "branch"),
            "base_ref": event.pop("base_ref", ""),
            "workflow_ref": "octo/module/.github/workflows/ci.yml@refs/heads/" + reference,
            "run_id": "7",
            "event": {"repository": {"default_branch": "main"}, **event},
        }

    def push(self, sha, before=ZERO, **event):
        return self.event("push", sha, before=before, **event)

    def tag(self, sha, name):
        return self.push(sha, ref_name=name, ref_type="tag")

    def pull_request(self, sha, base, head=None):
        pull = {"base": {"sha": base}, "head": {"sha": head or sha}}
        return self.event(
            "pull_request", sha, ref_name="5/merge", base_ref="main", pull_request=pull
        )

    # The jobs

    def job(self, github, matrix=None, name="test", path=None, **environment):
        """A new job: the temporary folder is empty again, caches and artifacts stay."""
        shutil.rmtree(self.temp, ignore_errors=True)
        self.temp.mkdir()
        path = [str(self.checker), *(path or [os.environ["PATH"]])]
        environment = {
            "PATH": os.pathsep.join(map(str, path)),
            "STANDIN_CALLS": str(self.calls_file),
            **environment,
        }
        folders = (self.workspace, self.temp, self.cache, self.artifacts)
        return Job(*folders, github, matrix, environment, name)

    def check(self, github, *, step="__p11lab_check", cancel_after=None, **settings):
        inputs = settings.pop("inputs", {})
        job = self.job(github, **settings)
        return job.run(CHECK, standard(inputs), step, cancel_after)

    def calls(self, command="ci"):
        """How the checker was called, without the questions about version and vectors."""
        if not self.calls_file.exists():
            return []
        lines = self.calls_file.read_text(encoding="utf-8").splitlines()
        calls = [json.loads(line) for line in lines]
        return [call for call in calls if call["arguments"][0] == command]


def standard(inputs):
    return {"checker": "installed", "module": "module.so"} | inputs


@pytest.fixture
def world(tmp_path, checker):
    return World(tmp_path, checker)
