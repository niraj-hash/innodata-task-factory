"""Docker sandbox: builds the task environment image and runs the test suite in it.

The image built here is byte-for-byte the environment/Dockerfile that ships in every task,
so a pass or fail in the pipeline means the same thing as a pass or fail under Harbor.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import uuid
from dataclasses import dataclass
from pathlib import Path

from .config import Config

HARNESS_DIR = Path(__file__).parent / "harness"

DOCKERFILE = """\
# Task environment: {slug} at {ref} ({commit}).
# Built by Harbor for every trial; the agent works in /app.
FROM {base_image}
RUN apt-get update \\
 && apt-get install -y --no-install-recommends {system_packages} \\
 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
RUN git init -q . \\
 && git remote add origin {url} \\
 && git fetch -q --depth 1 origin {commit} \\
 && git checkout -q --detach FETCH_HEAD \\
 && git remote remove origin \\
 && git config --global --add safe.directory /app \\
 && test "$(git rev-parse HEAD)" = "{commit}"
RUN pip install --no-cache-dir -e . {pip_install}
ENV PYTHONDONTWRITEBYTECODE=1
"""

SUITE_SCRIPT = """\
set -u
cd /app
for p in $(ls /tf/patches/*.patch 2>/dev/null | sort); do
  if ! git apply --whitespace=nowarn "$p" 2> /tf/out/apply_error.txt; then
    echo "$p" >> /tf/out/apply_error.txt
    exit 3
  fi
done
PYTHONPATH=/tf/harness TF_REPORT=/tf/out/results.json \\
  timeout {timeout} python -m pytest -p tf_report -p no:cacheprovider --continue-on-collection-errors -q {test_dir} > /tf/out/pytest.log 2>&1
exit 0
"""


@dataclass
class SuiteRun:
    results: dict | None       # tf_report output, None if pytest never finished
    log: str                   # tail of pytest output
    apply_error: str | None    # set when a patch did not apply

    @property
    def tests(self) -> dict[str, str]:
        return (self.results or {}).get("tests", {})


class Sandbox:
    def __init__(self, cfg: Config, commit: str, scratch: Path):
        self.cfg = cfg
        self.commit = commit
        self.scratch = scratch.resolve()
        self.image = f"task-factory/{cfg.repo.name}:{commit[:12]}"
        self.base_image = cfg.environment.base_image

    # ----------------------------------------------------------------- image
    def resolve_base_image(self) -> str:
        """Pin the base image by digest so every task builds the same environment."""
        name = self.cfg.environment.base_image
        if "@sha256:" in name:
            self.base_image = name
            return name
        subprocess.run(["docker", "pull", "-q", name], check=True, capture_output=True)
        out = subprocess.run(
            ["docker", "image", "inspect", "--format", "{{json .RepoDigests}}", name],
            check=True, capture_output=True, text=True,
        ).stdout
        digests = json.loads(out) or []
        if digests:
            self.base_image = f"{name}@{digests[0].split('@', 1)[1]}"
        return self.base_image

    def dockerfile(self) -> str:
        env, repo = self.cfg.environment, self.cfg.repo
        return DOCKERFILE.format(
            slug=repo.slug, ref=repo.ref, commit=self.commit, url=repo.url,
            base_image=self.base_image,
            system_packages=" ".join(env.system_packages),
            pip_install=" ".join(env.pip_install),
        )

    def build(self) -> str:
        proc = subprocess.run(
            ["docker", "build", "-q", "-t", self.image, "-"],
            input=self.dockerfile(), capture_output=True, text=True,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"docker build failed:\n{proc.stderr[-4000:]}")
        return self.image

    # ------------------------------------------------------------------ runs
    def _docker_run(self, args: list[str], mounts: list[tuple[Path, str, str]],
                    timeout: int, workdir: str = "/app") -> subprocess.CompletedProcess:
        cmd = ["docker", "run", "--rm", "--network", "none", "-w", workdir,
               "--memory", "4g", "--cpus", "2", "-e", "PYTHONDONTWRITEBYTECODE=1"]
        for host, target, mode in mounts:
            cmd += ["-v", f"{Path(host).resolve()}:{target}:{mode}"]
        cmd += [self.image, *args]
        try:
            return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                                  encoding="utf-8", errors="replace")
        except subprocess.TimeoutExpired as exc:
            return subprocess.CompletedProcess(cmd, 124, exc.stdout or "", f"timed out after {timeout}s")

    def run_suite(self, patches: list[str], timeout: int = 900, keep: Path | None = None) -> SuiteRun:
        """Apply the patches (in order) to a clean checkout and run the full test suite."""
        work = self.scratch / f"suite-{uuid.uuid4().hex[:10]}"
        (work / "patches").mkdir(parents=True)
        (work / "out").mkdir()
        shutil.copytree(HARNESS_DIR, work / "harness", ignore=shutil.ignore_patterns("__pycache__"))
        for i, text in enumerate(patches):
            (work / "patches" / f"{i:02d}.patch").write_text(text, encoding="utf-8")
        script = SUITE_SCRIPT.format(timeout=timeout, test_dir=self.cfg.repo.test_dir)
        proc = self._docker_run(["bash", "-c", script], [(work, "/tf", "rw")], timeout=timeout + 120)

        out = work / "out"
        apply_error = None
        err_file = out / "apply_error.txt"
        if proc.returncode == 3:
            apply_error = (err_file.read_text(errors="replace") if err_file.exists() else "") or proc.stderr or "patch did not apply"
        results = None
        if (out / "results.json").exists():
            results = json.loads((out / "results.json").read_text())
        log = (out / "pytest.log").read_text(errors="replace") if (out / "pytest.log").exists() else proc.stdout + proc.stderr
        if keep is not None:
            keep.mkdir(parents=True, exist_ok=True)
            for f in out.iterdir():
                shutil.copy2(f, keep / f.name)
        shutil.rmtree(work, ignore_errors=True)
        return SuiteRun(results=results, log=_tail(log, 120), apply_error=apply_error)

    def pytest_in_worktree(self, worktree: Path, pytest_args: list[str], timeout: int = 600) -> tuple[int, str]:
        """Run pytest against a live worktree (mounted read-only over /app). Used by the agent."""
        proc = self._docker_run(
            ["python", "-m", "pytest", "-p", "no:cacheprovider", *pytest_args],
            [(worktree, "/app", "ro")], timeout=timeout,
        )
        return proc.returncode, _tail(proc.stdout + proc.stderr, 150)


def _tail(text: str, lines: int) -> str:
    rows = text.splitlines()
    if len(rows) <= lines:
        return text
    return f"... ({len(rows) - lines} earlier lines omitted)\n" + "\n".join(rows[-lines:])
