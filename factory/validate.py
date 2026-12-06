"""The hackathon's validation matrix: Harbor nop (expect 0.0) and oracle (expect 1.0) per task."""

from __future__ import annotations

import json
import shutil
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

EXPECTED = {"nop": 0.0, "oracle": 1.0}


def harbor_bin() -> str:
    exe = shutil.which("harbor")
    if exe:
        return exe
    local = Path(__file__).resolve().parents[1] / ".venv" / "bin" / "harbor"
    if local.exists():
        return str(local)
    raise RuntimeError('Harbor CLI not found. Install it with: pip install "harbor==0.25.*"')


def run_harbor(task_dir: Path, agent: str, out_dir: Path) -> dict:
    """`harbor run -p <task_dir> -a <agent> -k 1 -o <out_dir> --no-delete -y`, then read the trial result."""
    out_dir.mkdir(parents=True, exist_ok=True)
    before = {p.name for p in out_dir.iterdir()}
    cmd = [harbor_bin(), "run", "-p", str(task_dir), "-a", agent, "-k", "1", "-o", str(out_dir), "--no-delete", "-y"]
    t0 = time.time()
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    seconds = round(time.time() - t0, 1)
    (out_dir / f"harbor-{agent}.log").write_text(proc.stdout + proc.stderr)

    jobs = sorted(p for p in out_dir.iterdir() if p.is_dir() and p.name not in before)
    trial_results = sorted(jobs[-1].glob("*/result.json")) if jobs else []
    reward, exception, grading = None, None, None
    if trial_results:
        data = json.loads(trial_results[0].read_text())
        rewards = (data.get("verifier_result") or {}).get("rewards") or {}
        reward = rewards.get("reward")
        exception = data.get("exception_info")
        g = trial_results[0].parent / "verifier" / "grading.json"
        if g.exists():
            grading = json.loads(g.read_text())
    # `--no-delete` (required by the guide's commands) leaves one image per trial; remove the ones
    # this run created once the results are read.
    for trial in (jobs[-1].iterdir() if jobs else []):
        if trial.is_dir():
            ref = f"{trial.name.lower()}__env-*"
            ids = subprocess.run(["docker", "images", "-q", "--filter", f"reference={ref}"],
                                 capture_output=True, text=True).stdout.split()
            if ids:
                subprocess.run(["docker", "image", "rm", "-f", *ids], capture_output=True)
    expected = EXPECTED.get(agent)
    return {
        "agent": agent,
        "command": " ".join(cmd),
        "exit_code": proc.returncode,
        "reward": reward,
        "expected": expected,
        "ok": reward is not None and expected is not None and abs(reward - expected) < 1e-9,
        "exception": exception,
        "grading_reason": (grading or {}).get("reason"),
        "seconds": seconds,
        "job_dir": str(jobs[-1]) if jobs else None,
    }


def validate_tasks(task_dirs: list[Path], evidence_dir: Path, workers: int = 2) -> list[dict]:
    jobs = [(t, agent) for t in task_dirs for agent in ("nop", "oracle")]

    def one(job):
        task_dir, agent = job
        res = run_harbor(task_dir, agent, evidence_dir / "harbor" / task_dir.name / agent)
        res["task"] = task_dir.name
        return res

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        results = list(pool.map(one, jobs))
    (evidence_dir / "validation.json").write_text(json.dumps(results, indent=1))
    return results
