"""Write a Harbor 0.25 task folder from a verified task."""

from __future__ import annotations

import json
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from . import __version__
from .config import Config
from .sandbox import HARNESS_DIR

TEMPLATES = Path(__file__).parent / "templates"


@dataclass
class TaskRecord:
    """Everything needed to write one task package."""

    task_id: str                  # folder name, e.g. "click-duration-param-type"
    slug: str
    title: str
    category: str
    instruction: str              # instruction.md text
    solution_patch: str           # non-test changes
    test_patch: str               # new test files only
    fail_to_pass: list[str]
    pass_to_pass: list[str]
    new_test_files: dict[str, str] = field(default_factory=dict)  # path -> content (readable copy)
    extra_metadata: dict = field(default_factory=dict)


def _toml_value(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return repr(v)
    if isinstance(v, (list, tuple)):
        return "[" + ", ".join(_toml_value(x) for x in v) + "]"
    return json.dumps(str(v), ensure_ascii=False)  # JSON string escapes are valid TOML basic strings


def _toml_table(name: str, values: dict) -> str:
    rows = [f"[{name}]"] + [f"{k} = {_toml_value(v)}" for k, v in values.items() if v is not None]
    return "\n".join(rows)


def task_toml(cfg: Config, commit: str, rec: TaskRecord, base_image: str) -> str:
    repo = cfg.repo
    description = rec.title
    meta = {
        "repository": repo.slug,
        "repository_url": f"https://github.com/{repo.slug}",
        "base_ref": repo.ref,
        "base_commit": commit,
        "base_commit_hash": commit,
        "license": repo.license,
        "language": repo.language,
        "test_runner": "pytest",
        "task_type": "feature",
        "category": rec.category,
        "variation_axis": rec.category,
        "fail_to_pass_count": len(rec.fail_to_pass),
        "pass_to_pass_count": len(rec.pass_to_pass),
        "environment_base_image": base_image,
        "generator": f"innodata-task-factory {__version__}",
        **rec.extra_metadata,
    }
    parts = [
        'schema_version = "1.1"',
        "",
        _toml_table("task", {
            "name": f"task-factory/{rec.task_id}",
            "version": "1.0.0",
            "description": description,
            "keywords": [repo.name, repo.language, "feature", rec.category],
        }),
        "",
        _toml_table("metadata", meta),
        "",
        _toml_table("verifier", {"timeout_sec": 900.0}),
        "",
        _toml_table("agent", {"timeout_sec": 3600.0}),
        "",
        _toml_table("environment", {
            "build_timeout_sec": 1200.0,
            "cpus": 2,
            "memory_mb": 4096,
            "storage_mb": 10240,
        }),
        "",
    ]
    return "\n".join(parts)


def write_task(cfg: Config, commit: str, dockerfile: str, base_image: str, rec: TaskRecord, out_dir: Path) -> Path:
    task_dir = out_dir / rec.task_id
    if task_dir.exists():
        shutil.rmtree(task_dir)
    (task_dir / "environment").mkdir(parents=True)
    (task_dir / "solution").mkdir()
    (task_dir / "tests" / "harness").mkdir(parents=True)

    (task_dir / "instruction.md").write_text(rec.instruction.strip() + "\n", encoding="utf-8")
    (task_dir / "task.toml").write_text(task_toml(cfg, commit, rec, base_image), encoding="utf-8")
    (task_dir / "environment" / "Dockerfile").write_text(dockerfile, encoding="utf-8")

    solve = TEMPLATES / "solve.sh"
    shutil.copy2(solve, task_dir / "solution" / "solve.sh")
    (task_dir / "solution" / "solution.patch").write_text(rec.solution_patch, encoding="utf-8")

    test_sh = (TEMPLATES / "test.sh").read_text().replace("__BASE_COMMIT__", commit)
    (task_dir / "tests" / "test.sh").write_text(test_sh, encoding="utf-8")
    (task_dir / "tests" / "test.patch").write_text(rec.test_patch, encoding="utf-8")
    (task_dir / "tests" / "fail_to_pass.json").write_text(json.dumps(rec.fail_to_pass, indent=1) + "\n")
    (task_dir / "tests" / "pass_to_pass.json").write_text(json.dumps(rec.pass_to_pass, indent=1) + "\n")
    for name in ("tf_report.py", "grade.py"):
        shutil.copy2(HARNESS_DIR / name, task_dir / "tests" / "harness" / name)
    if rec.new_test_files:
        readable = task_dir / "tests" / "feature_tests"
        readable.mkdir()
        for path, content in rec.new_test_files.items():
            (readable / Path(path).name).write_text(content, encoding="utf-8")
        (readable / "README.md").write_text(
            "Readable copy of the hidden feature tests. The verifier applies ../test.patch, "
            "which adds exactly these files; this folder is not used when grading.\n"
        )
    for script in (task_dir / "solution" / "solve.sh", task_dir / "tests" / "test.sh"):
        script.chmod(0o755)
    return task_dir


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:60]
