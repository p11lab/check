"""Runs the steps of a composite action as the GitHub runner does.

The `run` steps are real. The other actions are replaced by stand-ins that keep to the rules
which matter here: a cache is found by its key and path, and never written twice; an artifact
name is used once in each attempt; a single matching artifact is unpacked without a folder.
"""

import fnmatch
import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import yaml

BASH = os.environ.get("TEST_BASH") or shutil.which("bash")
TOKEN = re.compile(r"'(?:[^']|'')*'|\|\||&&|==|!=|!|\(|\)|,|[A-Za-z_][\w.\-]*|\d+")
STATUS = re.compile(r"\b(always|success|failure|cancelled)\(\)")


class StrictLoader(yaml.SafeLoader):
    """GitHub refuses a mapping that has a key twice; PyYAML takes the last one."""

    def construct_mapping(self, node, deep=False):
        keys = [self.construct_object(key, deep=True) for key, _ in node.value]
        twice = {key for key in keys if keys.count(key) > 1}
        if twice:
            raise yaml.YAMLError(f"{node.start_mark}: key twice: {twice}")
        return super().construct_mapping(node, deep)


def load(folder):
    return yaml.load((Path(folder) / "action.yml").read_text(encoding="utf-8"), StrictLoader)


def text(value):
    """How a value looks when an expression puts it into a text."""
    if value is None:
        return ""
    return str(value).lower() if isinstance(value, bool) else str(value)


@dataclass
class Job:
    """One job: its context, its temporary folder, and what stays in the repository after it."""

    workspace: Path
    temp: Path
    cache: Path
    artifacts: Path
    github: dict
    matrix: dict | None = None
    environment: dict = field(default_factory=dict)
    name: str = "test"
    #: Artifact names of this job. A second attempt can use those of the first again.
    uploaded: set = field(default_factory=set)

    def run(self, action, inputs=None, step="__p11lab_check", cancel_after=None):
        return Call(self, Path(action), inputs or {}, step, cancel_after).run()


@dataclass
class Result:
    success: bool
    outputs: dict
    steps: dict
    log: str
    summary: str
    caches: list


class Call:
    def __init__(self, job, action, inputs, step, cancel_after):
        self.job, self.action, self.step, self.cancel_after = job, action, step, cancel_after
        self.definition = load(action)
        known = self.definition["inputs"]
        assert not set(inputs) - set(known), f"unknown inputs: {set(inputs) - set(known)}"
        defaults = {name: text(value.get("default", "")) for name, value in known.items()}
        self.context = {
            "inputs": defaults | inputs,
            "github": job.github | {"job": job.name},
            "matrix": job.matrix,
            "runner": {"os": "Linux", "arch": "X64", "temp": str(job.temp)},
            "steps": {},
        }
        self.status, self.log, self.summary, self.caches = "success", [], [], []

    # Expressions

    def look_up(self, path):
        value = self.context
        for part in path.split("."):
            value = value.get(part) if isinstance(value, dict) else None
        return "" if value is None else value

    def evaluate(self, expression):
        """Turn the operators into those of Python: && and || give back an operand there too."""
        words = TOKEN.findall(expression)
        functions = {
            "always": lambda: True,
            "success": lambda: self.status == "success",
            "failure": lambda: self.status == "failure",
            "cancelled": lambda: self.status == "cancelled",
            "format": lambda form, *values: form.format(*values),
            "startsWith": lambda value, start: text(value).lower().startswith(start.lower()),
            "toJSON": lambda value: json.dumps(value or None, indent=2),
        }
        code = []
        for index, word in enumerate(words):
            if word.startswith("'"):
                code.append(repr(word[1:-1].replace("''", "'")))
            elif word in ("||", "&&", "!"):
                code.append({"||": " or ", "&&": " and ", "!": " not "}[word])
            elif word in ("==", "!=", "(", ")", ",") or word.isdigit() or word in functions:
                code.append(word)
            elif word in ("true", "false", "null"):
                code.append({"true": "True", "false": "False", "null": "None"}[word])
            else:
                assert words[index + 1 : index + 2] != ["("], f"unknown function {word}"
                code.append(f"look_up({word!r})")
        return eval("".join(code), {"look_up": self.look_up, **functions})

    def fill(self, value):
        return re.sub(
            r"\$\{\{(.*?)\}\}", lambda m: text(self.evaluate(m[1])), text(value), flags=re.DOTALL
        )

    def wanted(self, step):
        condition = re.sub(r"^\$\{\{|\}\}$", "", text(step.get("if", "")).strip())
        if not STATUS.search(condition):
            condition = f"success() && ({condition})" if condition else "success()"
        return bool(self.evaluate(condition))

    # Steps

    def run(self):
        for number, step in enumerate(self.definition["runs"]["steps"]):
            outcome, outputs = "skipped", {}
            if self.wanted(step):
                outputs = {}
                good = self.run_step(number, step, outputs)
                outcome = "success" if good else "failure"
                if self.status == "cancelled" and not good:
                    outcome = "cancelled"
                elif not good and self.fill(step.get("continue-on-error", "false")) != "true":
                    self.status = "failure"
            self.context["steps"][step.get("id", f"__{number}")] = {
                "outputs": outputs,
                "outcome": outcome,
                "name": step["name"],
            }
        outputs = {k: self.fill(v["value"]) for k, v in self.definition["outputs"].items()}
        return Result(
            self.status == "success",
            outputs,
            {s["name"]: s["outcome"] for s in self.context["steps"].values()},
            "\n".join(self.log),
            "".join(self.summary),
            self.caches,
        )

    def run_step(self, number, step, outputs):
        if "run" in step:
            return self.run_script(number, step, outputs)
        options = {name: self.fill(value) for name, value in step.get("with", {}).items()}
        action = step["uses"].partition("@")[0].replace("/", "_").replace("-", "_")
        return getattr(self, action)(options, outputs)

    def run_script(self, number, step, outputs):
        files = {
            name: self.job.temp / f"_{name}_{number}" for name in ("output", "summary", "step")
        }
        for name in ("output", "summary"):
            files[name].write_text("", encoding="utf-8")
        files["step"].write_text(step["run"], encoding="utf-8", newline="\n")
        environment = {
            name: value
            for name, value in os.environ.items()
            if not name.startswith(("GITHUB_", "RUNNER_", "PYTHON", "P11TEST_", "UV_", "VIRTUAL_"))
        }
        github = self.job.github
        environment |= {
            "GITHUB_ACTION": self.step,
            "GITHUB_ACTION_PATH": str(self.action),
            "GITHUB_EVENT_NAME": github["event_name"],
            "GITHUB_JOB": self.job.name,
            "GITHUB_OUTPUT": str(files["output"]),
            "GITHUB_REF_NAME": github["ref_name"],
            "GITHUB_REF_TYPE": github["ref_type"],
            "GITHUB_SHA": github["sha"],
            "GITHUB_STEP_SUMMARY": str(files["summary"]),
            "GITHUB_WORKFLOW_REF": github["workflow_ref"],
            "GITHUB_WORKSPACE": str(self.job.workspace),
            "RUNNER_ARCH": "X64",
            "RUNNER_OS": "Linux",
            "RUNNER_TEMP": str(self.job.temp),
        }
        environment |= self.job.environment
        environment |= {name: self.fill(value) for name, value in step.get("env", {}).items()}
        assert step["shell"] == "bash"
        with subprocess.Popen(
            [BASH, "--noprofile", "--norc", "-e", "-o", "pipefail", files["step"]],
            cwd=self.job.workspace,
            env=environment,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
        ) as process:
            self.cancel(process, step)
            log = process.communicate(timeout=300)[0]
        self.log.append(log)
        self.summary.append(files["summary"].read_text(encoding="utf-8"))
        for line in files["output"].read_text(encoding="utf-8").splitlines():
            name, _, value = line.partition("=")
            outputs[name] = value
        return process.returncode == 0

    def cancel(self, process, step):
        """A cancelled job: the runner signals the first process of the step, and nothing else."""
        if self.cancel_after is None or STATUS.search(text(step.get("if", ""))):
            return
        for line in process.stdout:
            self.log.append(line)
            if line.startswith(self.cancel_after):
                self.status = "cancelled"
                process.send_signal(signal.SIGINT)
                return

    # Stand-ins for the other actions

    def astral_sh_setup_uv(self, options, outputs):
        return shutil.which("uv") is not None

    def cached(self, options):
        # The runner keeps its temporary folder in one place, and the path is part of the cache.
        name = hashlib.sha256(f"{options['key']}\n{options['path']}".encode()).hexdigest()
        return self.job.cache / name

    def actions_cache_restore(self, options, outputs):
        assert options["key"] and options["path"] and len(options["key"]) <= 512
        assert "," not in options["key"]
        cached = self.cached(options)
        hit = cached.is_dir()
        outputs["cache-hit"] = "true" if hit else ""
        if options.get("lookup-only") == "true":
            return True
        self.caches.append(("hit" if hit else "miss", options["key"]))
        if hit:
            shutil.copytree(cached, options["path"], dirs_exist_ok=True)
        return True

    def actions_cache_save(self, options, outputs):
        cached = self.cached(options)
        self.caches.append(("refused" if cached.exists() else "saved", options["key"]))
        if not cached.exists():
            shutil.copytree(options["path"], cached)
        return True

    def actions_upload_artifact(self, options, outputs):
        source, target = Path(options["path"]), self.job.artifacts / options["name"]
        if not source.is_dir() or not any(source.iterdir()):
            return options["if-no-files-found"] != "error"
        if options["name"] in self.job.uploaded:
            self.log.append(f"an artifact with this name already exists: {options['name']}")
            return False
        self.job.uploaded.add(options["name"])
        shutil.rmtree(target, ignore_errors=True)
        shutil.copytree(source, target, ignore=shutil.ignore_patterns(".*"))
        outputs["artifact-url"] = f"https://example.invalid/{options['name']}"
        return True

    def actions_download_artifact(self, options, outputs):
        found = [
            folder
            for folder in sorted(self.job.artifacts.iterdir())
            if fnmatch.fnmatch(folder.name, options["pattern"])
        ]
        for folder in found:
            target = Path(options["path"])
            shutil.copytree(
                folder, target if len(found) == 1 else target / folder.name, dirs_exist_ok=True
            )
        return True
