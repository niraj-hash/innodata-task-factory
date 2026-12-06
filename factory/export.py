"""Copy a finished run into the submission folder, then scan it for secrets.

Layout written to <dest>/:
  tasks/<task-id>/     the Harbor task packages
  evidence/            validation.json, mutation/, harbor/ (full Harbor job folders)
  run/                 REPORT.md, metrics.json, run.json, baseline.json, ideas.json, selection.json,
                       outcomes.json, work/<idea>/ (transcripts, verification rounds, drafts; no checkouts),
                       llm/ (model call summaries)
"""

from __future__ import annotations

import os
import re
import shutil
from pathlib import Path

SECRET_PATTERNS = {
    "Anthropic key": re.compile(r"sk-ant-[A-Za-z0-9_\-]{16,}"),
    "AWS access key": re.compile(r"AKIA[0-9A-Z]{16}"),
    "GitHub token": re.compile(r"gh[pousr]_[A-Za-z0-9]{30,}"),
    "Google API key": re.compile(r"AIza[0-9A-Za-z_\-]{30,}"),
    "private key": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
}
RUN_FILES = ["REPORT.md", "metrics.json", "run.json", "baseline.json", "profile.json", "ideas.json", "selection.json",
             "outcomes.json", "pipeline.log"]


def scan_for_secrets(root: Path) -> list[str]:
    """Return 'path: kind' for every file that looks like it holds a secret (values are never returned)."""
    exact = [v for k, v in os.environ.items() if k.endswith(("_API_KEY", "_TOKEN", "_SECRET")) and len(v) >= 16]
    findings = []
    for path in sorted(p for p in root.rglob("*") if p.is_file()):
        try:
            text = path.read_text(errors="ignore")
        except OSError:
            continue
        for kind, rx in SECRET_PATTERNS.items():
            if rx.search(text):
                findings.append(f"{path.relative_to(root)}: {kind}")
        if any(v in text for v in exact):
            findings.append(f"{path.relative_to(root)}: value of a secret environment variable")
    return findings


def export(run_dir: Path, dest: Path) -> dict:
    if dest.exists():
        shutil.rmtree(dest)
    (dest / "run").mkdir(parents=True)
    shutil.copytree(run_dir / "tasks", dest / "tasks")
    if (run_dir / "evidence").exists():
        shutil.copytree(run_dir / "evidence", dest / "evidence")
    for name in RUN_FILES:
        if (run_dir / name).exists():
            shutil.copy2(run_dir / name, dest / "run" / name)
    if (run_dir / "work").exists():
        shutil.copytree(run_dir / "work", dest / "run" / "work",
                        ignore=shutil.ignore_patterns("repo", "__pycache__"))
    if (run_dir / "llm").exists():
        shutil.copytree(run_dir / "llm", dest / "run" / "llm")
    findings = scan_for_secrets(dest)
    size = sum(p.stat().st_size for p in dest.rglob("*") if p.is_file())
    return {"dest": str(dest), "bytes": size, "secret_findings": findings}
