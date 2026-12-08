#!/usr/bin/env python3
"""Build the web explorer (site/dist/) from the factory's run folders.

    .venv/bin/python site/build.py          # data + static files -> site/dist/
    node site/check.mjs                     # optional: re-run every trial under Pyodide, compare with Docker
    .venv/bin/python site/build.py          # again, to include the check results

Reads the submitted run (output/, pallets/click 8.5.1) and the reuse run
(examples/itsdangerous-2.2.0/), plus the repositories cached in work/repos/ (cloned from the
config's URL when missing). Everything the page shows comes from those folders.

For the in-browser verifier it also writes, per task, the files the reference solution changes and
every mutant the mutation stage graded. Mutants are rebuilt with factory.mutate (ids are
deterministic), and their recorded Docker results come from evidence/mutation/.
"""

from __future__ import annotations

import difflib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from factory import mutate  # noqa: E402

SITE = ROOT / "site"
DIST = Path(os.environ.get("TF_SITE_DIST", SITE / "dist"))
CHECKS = Path(os.environ.get("TF_SITE_CHECKS", SITE / "browser-check"))

RUNS = [
    {"id": "click", "dir": "output", "config": "configs/click.toml",
     "label": "pallets/click 8.5.1", "kind": "Submitted run",
     "note": "The run submitted for Track 1: categories written by hand in the config."},
    {"id": "itsdangerous", "dir": "examples/itsdangerous-2.2.0", "config": "configs/itsdangerous.toml",
     "label": "pallets/itsdangerous 2.2.0", "kind": "Reuse check",
     "note": "Same code, second repository: only a config file, the profile and categories were derived by the model."},
]

TRANSCRIPT_OUTPUT_LIMIT = 5000
LINE_RE = re.compile(r"[^\n]*\n|[^\n]+$")


# ------------------------------------------------------------------ helpers
def clean(obj):
    """Drop this machine's absolute paths from anything published."""
    prefix = str(ROOT)
    if isinstance(obj, str):
        return obj.replace(prefix + "/", "").replace(prefix, ".")
    if isinstance(obj, list):
        return [clean(x) for x in obj]
    if isinstance(obj, dict):
        return {k: clean(v) for k, v in obj.items()}
    return obj


def text(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8")
    except (FileNotFoundError, UnicodeDecodeError, IsADirectoryError):
        return None


def jload(path: Path, default=None):
    t = text(path)
    return json.loads(t) if t is not None else default


def dump(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(clean(data), separators=(",", ":"), ensure_ascii=False), encoding="utf-8")


def lines(s: str) -> list[str]:
    return LINE_RE.findall(s)


def edits(a: str, b: str) -> list:
    """Line edits turning a into b: [[start, end, [new lines]], ...] against a's lines."""
    al, bl = lines(a), lines(b)
    out = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, al, bl, autojunk=False).get_opcodes():
        if tag != "equal":
            out.append([i1, i2, bl[j1:j2]])
    return out


def apply_edits(a: str, ed: list) -> str:
    al = lines(a)
    for i1, i2, new in reversed(ed):
        al[i1:i2] = new
    return "".join(al)


def patch_paths(patch: str) -> list[str]:
    return re.findall(r"(?m)^\+\+\+ b/(.+)$", patch)


def apply_patch(base: dict[str, str], patch: str) -> dict[str, str]:
    """Apply a unified git diff to files from `base`; returns {path: new content} for the touched files."""
    touched = patch_paths(patch)
    with tempfile.TemporaryDirectory() as tmp:
        for p in touched:
            if p in base:
                f = Path(tmp, p)
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_text(base[p], encoding="utf-8")
        r = subprocess.run(["git", "apply", "--whitespace=nowarn", "-"], input=patch, text=True,
                           cwd=tmp, capture_output=True)
        if r.returncode != 0:
            raise RuntimeError(r.stderr.strip())
        return {p: Path(tmp, p).read_text(encoding="utf-8") for p in touched if Path(tmp, p).exists()}


def repo_files(repo: Path, commit: str, keep) -> dict[str, str]:
    """Text files of the repository at `commit` whose path passes keep(path)."""
    with tempfile.TemporaryDirectory() as tmp:
        archive = subprocess.run(["git", "-C", str(repo), "archive", commit], capture_output=True, check=True)
        subprocess.run(["tar", "-x", "-C", tmp], input=archive.stdout, check=True)
        out = {}
        for f in sorted(Path(tmp).rglob("*")):
            rel = f.relative_to(tmp).as_posix()
            if f.is_file() and keep(rel) and f.stat().st_size < 400_000:
                try:
                    out[rel] = f.read_text(encoding="utf-8")
                except UnicodeDecodeError:
                    pass
        return out


def ensure_repo(cfg: dict, commit: str) -> Path:
    repo = ROOT / "work" / "repos" / cfg["repo"]["name"]
    if not repo.exists():
        repo.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["git", "clone", "-q", cfg["repo"]["url"], str(repo)], check=True)
    if subprocess.run(["git", "-C", str(repo), "cat-file", "-e", commit + "^{commit}"]).returncode != 0:
        subprocess.run(["git", "-C", str(repo), "fetch", "-q", "origin", commit], check=True)
    return repo


# ------------------------------------------------------------------ mutants
def rebuild_mutants(base: dict[str, str], solved: dict[str, str], solution: str,
                    source_dirs: list[str]) -> dict[str, dict[str, str]]:
    """{mutant_id: {path: full content}} for every candidate factory.mutate would build."""
    out: dict[str, dict[str, str]] = {}
    for m in mutate.hunk_drop_mutants(solution, source_dirs):
        try:
            out[m.mutant_id] = apply_patch(base, m.patch)
        except RuntimeError:
            pass  # recorded as "did not apply" by the mutation stage as well
    for path, added in mutate._added_lines(solution).items():
        if not any(path.startswith(d) for d in source_dirs) or path not in solved:
            continue
        original = solved[path]
        rows = original.splitlines(keepends=True)
        for n, (row, c0, c1, rep, _desc) in enumerate(mutate._sites(original, added)):
            t = rows[row - 1]
            out[f"op-{Path(path).stem}-{row}-{n}"] = {path: "".join(rows[: row - 1] + [t[:c0] + rep + t[c1:]] + rows[row:])}
        for n, (first, last, _desc) in enumerate(mutate._deletion_sites(original, added)):
            indent = re.match(r"\s*", rows[first - 1]).group(0)
            out[f"del-{Path(path).stem}-{first}-{n}"] = {path: "".join(rows[: first - 1] + [f"{indent}pass\n"] + rows[last:])}
    return out


# ------------------------------------------------------------------ work records
def transcript(path: Path) -> list:
    out = []
    t = text(path)
    if not t:
        return out
    for line in t.splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        d = r.get("data")
        if isinstance(d, dict) and isinstance(d.get("output"), str) and len(d["output"]) > TRANSCRIPT_OUTPUT_LIMIT:
            d["output"] = d["output"][:TRANSCRIPT_OUTPUT_LIMIT] + f"\n… ({len(d['output']) - TRANSCRIPT_OUTPUT_LIMIT} more characters)"
        if isinstance(d, dict) and isinstance(d.get("input"), dict):
            for k, v in d["input"].items():
                if isinstance(v, str) and len(v) > 12000:
                    d["input"][k] = v[:12000] + "\n… (truncated)"
        out.append(r)
    return out


def work_record(work: Path) -> dict:
    rec = {"transcript": transcript(work / "agent_transcript.jsonl"), "verifications": [], "reviews": {},
           "instructions": {}, "upstream": None, "state": jload(work / "state.json")}
    for f in sorted(work.glob("verification-*.json"), key=lambda p: int(re.search(r"(\d+)", p.stem).group(1))):
        v = jload(f) or {}
        logs = v.get("logs")
        if isinstance(logs, dict):
            logs = {k: (s[-3000:] if isinstance(s, str) else s) for k, s in logs.items()}
        elif isinstance(logs, str):
            logs = logs[-3000:]
        rec["verifications"].append({
            "round": int(re.search(r"(\d+)", f.stem).group(1)), "ok": v.get("ok"), "problems": v.get("problems", []),
            "fail_to_pass": len(v.get("fail_to_pass") or []), "logs": logs,
            "at_base": _outcome_counts(v.get("at_base")), "with_solution": _outcome_counts(v.get("with_solution")),
        })
    for f in sorted(work.glob("*reviews.json")):
        rec["reviews"][f.stem] = jload(f)
    for f in sorted(work.glob("*.md")):
        rec["instructions"][f.name] = text(f)
    up = jload(work / "upstream_check.json")
    if up:
        oc = up.get("outcomes") or {}
        rec["upstream"] = {"commit": up.get("upstream_commit"), "apply_error": up.get("apply_error"),
                           "counts": _count(oc.values()), "total": len(oc)}
    return rec


def _count(values) -> dict:
    c: dict[str, int] = {}
    for v in values:
        c[v] = c.get(v, 0) + 1
    return c


def _outcome_counts(x):
    if isinstance(x, dict) and "tests" in x and isinstance(x["tests"], dict):
        return _count(x["tests"].values())
    if isinstance(x, dict) and all(isinstance(v, str) for v in x.values()):
        return _count(x.values())
    if isinstance(x, list):  # repeated runs (the solution is run three times)
        return [_outcome_counts(r) for r in x]
    return x if not isinstance(x, dict) else {k: v for k, v in x.items() if not isinstance(v, (dict, list))}


def harbor_record(evidence: Path, task: str, validation: list) -> dict:
    out = {}
    for v in validation:
        if v.get("task") != task:
            continue
        agent = v["agent"]
        entry = {k: v.get(k) for k in ("agent", "reward", "expected", "ok", "grading_reason", "seconds", "exception", "command")}
        # the newest job of this agent that kept its verifier logs
        jobs = sorted((evidence / "harbor" / task / agent).glob("*/*/verifier/test-stdout.txt"), reverse=True)
        if jobs:
            vdir = jobs[0].parent
            entry["job"] = vdir.parent.parent.name
            entry["test_stdout"] = text(vdir / "test-stdout.txt")
            g = jload(vdir / "grading.json") or {}
            g.pop("outcomes", None)
            entry["grading"] = g
            res = jload(vdir.parent / "result.json") or {}
            entry["trial"] = {k: res.get(k) for k in ("trial_name", "started_at", "finished_at", "verifier_result")}
        out[agent] = entry
    return out


# ------------------------------------------------------------------ build
def build_run(spec: dict) -> dict:
    rdir = ROOT / spec["dir"]
    cfg = tomllib.loads((ROOT / spec["config"]).read_text())
    run = jload(rdir / "run" / "run.json")
    metrics = jload(rdir / "run" / "metrics.json")
    commit = run["base"]["commit"]
    source_dirs = cfg["repo"]["source_dirs"]
    test_dir = cfg["repo"].get("test_dir", "tests")
    src_root = str(Path(source_dirs[0]).parent)
    repo = ensure_repo(cfg, commit)
    out_dir = DIST / "data" / spec["id"]

    # files the browser needs to run the suite at the base commit
    root_cfg = {"pyproject.toml", "setup.cfg", "pytest.ini", "tox.ini", "conftest.py"}
    base = repo_files(repo, commit, lambda p: p in root_cfg or any(p.startswith(d + "/") for d in source_dirs)
                      or p.startswith(test_dir + "/"))
    harness = {"grade.py": text(ROOT / "factory" / "harness" / "grade.py"),
               "tf_report.py": text(ROOT / "factory" / "harness" / "tf_report.py")}
    extra = [p for p in cfg.get("environment", {}).get("pip_install", []) if not p.lower().startswith("pytest")]
    dump(out_dir / "py" / "base.json", {"files": base, "harness": harness, "src_root": src_root,
                                         "test_dir": test_dir, "packages": extra})

    ideas = (jload(rdir / "run" / "ideas.json") or {}).get("ideas", [])
    selection = jload(rdir / "run" / "selection.json") or {}
    outcomes = jload(rdir / "run" / "outcomes.json") or []
    validation = jload(rdir / "evidence" / "validation.json") or []
    by_slug = {o["slug"]: o for o in outcomes}
    rejected = {r["slug"]: r for r in selection.get("rejected", [])}
    for idea in ideas:
        s = idea.get("slug")
        idea["status"] = ("selected" if s in selection.get("selected", []) else "rejected" if s in rejected
                          else "reserve" if s in selection.get("reserves", []) else "not selected")
        if s in rejected:
            idea["reject_reasons"] = rejected[s].get("reasons", [])
        if s in by_slug:
            idea["task"] = by_slug[s].get("task")

    check = jload(CHECKS / f"{spec['id']}.json")
    tasks_summary = []
    total_mutants = total_killed = 0
    for o in outcomes:
        if not o.get("ok"):
            continue
        name, slug = o["task"], o["slug"]
        tdir = rdir / "tasks" / name
        mut = jload(rdir / "evidence" / "mutation" / f"{name}.json") or {}
        total_mutants += mut.get("mutants") or 0
        total_killed += mut.get("killed") or 0
        idea = next((i for i in ideas if i.get("slug") == slug), {})
        files = {}
        for rel in ["instruction.md", "task.toml", "environment/Dockerfile", "solution/solve.sh",
                    "solution/solution.patch", "tests/test.sh", "tests/test.patch", "tests/fail_to_pass.json",
                    "tests/harness/grade.py", "tests/harness/tf_report.py"]:
            t = text(tdir / rel)
            if t is not None:
                files[rel] = t
        for f in sorted((tdir / "tests" / "feature_tests").glob("*")):
            files[f"tests/feature_tests/{f.name}"] = text(f)
        p2p = jload(tdir / "tests" / "pass_to_pass.json") or []
        f2p = jload(tdir / "tests" / "fail_to_pass.json") or []
        harbor = harbor_record(rdir / "evidence", name, validation)
        task = {
            "name": name, "slug": slug, "title": idea.get("title"), "category": o["metrics"].get("category"),
            "idea": idea, "metrics": o["metrics"], "files": files, "pass_to_pass_count": len(p2p),
            "harbor": harbor, "mutation": mut, "work": work_record(rdir / "run" / "work" / slug),
        }
        dump(out_dir / "tasks" / f"{name}.json", task)

        # in-browser trials: solution files and every graded mutant, as edits against the solved files
        solution = files["solution/solution.patch"]
        tests_added = apply_patch(base, files["tests/test.patch"])
        solved = apply_patch(base, solution)
        solved = {p: c for p, c in solved.items() if p in base or any(p.startswith(d + "/") for d in source_dirs)}
        rebuilt = rebuild_mutants(base, solved, solution, source_dirs)
        mutants = []
        for d in mut.get("details", []):
            m = dict(d)
            files_m = rebuilt.get(d["mutant_id"])
            if files_m is None:
                m["edits"] = None
            else:
                files_m = dict(files_m)
                if d["kind"] == "hunk_drop":
                    # a file whose only hunk was dropped is left out of the rebuilt patch: it stays at base
                    for p in solved:
                        files_m.setdefault(p, base.get(p))
                m["edits"], m["delete"] = {}, []
                for p, content in files_m.items():
                    if content is None:
                        m["delete"].append(p)
                        continue
                    ref = solved.get(p, base.get(p, ""))
                    if content != ref:
                        e = edits(ref, content)
                        assert apply_edits(ref, e) == content, (name, d["mutant_id"], p)
                        m["edits"][p] = e
            mutants.append(m)
        dump(out_dir / "py" / f"{name}.json", {
            "task": name, "tests": tests_added, "solution": solved, "fail_to_pass": f2p,
            "pass_to_pass": p2p, "mutants": mutants,
        })

        tasks_summary.append({
            "name": name, "slug": slug, "title": idea.get("title"), "category": o["metrics"].get("category"),
            "user_story": idea.get("user_story"), "fail_to_pass": len(f2p), "pass_to_pass": len(p2p),
            "solution_lines": o["metrics"].get("solution_lines_changed"), "solution_files": o["metrics"].get("solution_files"),
            "repair_rounds": o["metrics"].get("repair_rounds"), "agent_turns": o["metrics"].get("agent_turns"),
            "instruction_words": o["metrics"].get("instruction_words"),
            "harbor": {a: {"reward": h.get("reward"), "expected": h.get("expected"), "ok": h.get("ok"),
                           "seconds": h.get("seconds"), "grading_reason": h.get("grading_reason")} for a, h in harbor.items()},
            "mutation": {k: mut.get(k) for k in ("mutants", "killed", "score", "survivors", "by_kind")},
        })

    summary = {
        "id": spec["id"], "label": spec["label"], "kind": spec["kind"], "note": spec["note"],
        "repo": run["repo"], "repo_url": cfg["repo"]["url"].removesuffix(".git"), "base": run["base"],
        "upstream": run.get("upstream"), "model": run.get("model"), "environment_image": run.get("environment_image"),
        "started_at": run.get("started_at"), "finished_at": run.get("finished_at"),
        "timings": run.get("timings_sec"), "llm_usage": run.get("llm_usage"), "reinstruct": run.get("reinstruct"),
        "baseline": metrics.get("baseline"), "cost_usd": _cost(text(rdir / "run" / "REPORT.md")),
        "config_text": text(ROOT / spec["config"]), "profile": _profile(rdir, cfg),
        "ideas": ideas, "selection": {k: selection.get(k) for k in ("selected", "reserves", "variation_check", "swaps")},
        "rejected": selection.get("rejected", []), "tasks": tasks_summary,
        "mutants": total_mutants, "killed": total_killed,
        "harbor_all_ok": all(v.get("ok") for v in validation),
        "harbor_checks": len(validation),
        "report_md": text(rdir / "run" / "REPORT.md"), "pipeline_log": text(rdir / "run" / "pipeline.log"),
        "browser_check": check,
    }
    dump(out_dir / "run.json", summary)
    return {k: summary[k] for k in ("id", "label", "kind", "note", "repo", "base", "model", "baseline", "cost_usd",
                                    "mutants", "killed", "harbor_all_ok", "harbor_checks", "timings")} | {
        "tasks": len(tasks_summary), "categories": sorted({t["category"] for t in tasks_summary}),
        "browser_check": (check or {}).get("summary")}


def _profile(rdir: Path, cfg: dict) -> dict:
    """The library profile the run used: derived by the model (profile.json) or written in the config."""
    derived = jload(rdir / "run" / "profile.json")
    if derived:
        return {"source": derived.get("source", "derived"), **(derived.get("profile") or {})}
    return {"source": "config", **cfg.get("profile", {})}


def _cost(report: str | None):
    m = re.search(r"Estimated cost: \$([\d.]+)", report or "")
    return float(m.group(1)) if m else None


def main() -> None:
    if DIST.exists():
        shutil.rmtree(DIST)
    shutil.copytree(SITE / "static", DIST)
    index = {"runs": [build_run(spec) for spec in RUNS],
             "repo_url": "https://github.com/niraj-hash/innodata-task-factory",
             "built_from": subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"], capture_output=True,
                                          text=True).stdout.strip()}
    dump(DIST / "data" / "index.json", index)
    (DIST / ".nojekyll").write_text("")
    size = sum(f.stat().st_size for f in DIST.rglob("*") if f.is_file())
    print(f"site/dist: {sum(1 for f in DIST.rglob('*') if f.is_file())} files, {size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
