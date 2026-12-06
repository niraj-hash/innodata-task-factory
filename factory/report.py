"""Build REPORT.md and metrics.json from the files a run left behind (no live state needed)."""

from __future__ import annotations

import json
from pathlib import Path

from .config import Config
from .llm import PRICES


def _load(path: Path, default=None):
    return json.loads(path.read_text()) if path.exists() else default


def _cost(model: str, usage: dict) -> float | None:
    p = PRICES.get(model)
    if not p or not usage:
        return None
    return round(sum(row.get(k, 0) * p[k] for row in usage.values()
                     for k in ("input", "output", "cache_write", "cache_read")) / 1e6, 2)


def write(cfg: Config, run_dir: Path) -> Path:
    run = _load(run_dir / "run.json", {})
    baseline = _load(run_dir / "baseline.json", {})
    ideas = (_load(run_dir / "ideas.json", {}) or {}).get("ideas", [])
    selection = _load(run_dir / "selection.json", {}) or {}
    outcomes = _load(run_dir / "outcomes.json", []) or []
    validation = _load(run_dir / "evidence" / "validation.json", []) or []
    mutation = {p.stem: _load(p) for p in sorted((run_dir / "evidence" / "mutation").glob("*.json"))} \
        if (run_dir / "evidence" / "mutation").exists() else {}
    tasks = sorted(p.name for p in (run_dir / "tasks").iterdir() if (p / "task.toml").exists()) \
        if (run_dir / "tasks").exists() else []
    by_idea = {i["slug"]: i for i in ideas}
    val = {(v["task"], v["agent"]): v for v in validation}
    usage = run.get("llm_usage", {})
    model = run.get("model", cfg.model.name)

    # Verification rounds that failed before a task succeeded (automatic repairs).
    repairs = []
    for o in outcomes:
        work = run_dir / "work" / o["slug"]
        for vf in sorted(work.glob("verification-*.json")):
            v = _load(vf)
            if not v["ok"]:
                repairs.append((o["slug"], vf.stem, v["problems"]))

    metrics = {
        "repo": run.get("repo"), "base": run.get("base"), "model": model,
        "baseline": {"collected": len(baseline.get("all_tests", [])), "pass_to_pass": len(baseline.get("pass_to_pass", []))},
        "ideas": len(ideas), "rejected": len(selection.get("rejected", [])),
        "selected": selection.get("selected", []),
        "tasks_packaged": len(tasks),
        "tasks_failed": [o["slug"] for o in outcomes if not o["ok"]],
        "harbor": {t: {a: val.get((t, a), {}).get("reward") for a in ("nop", "oracle")} for t in tasks},
        "harbor_all_ok": bool(validation) and all(v["ok"] for v in validation),
        "mutation": {t: {"mutants": m["mutants"], "killed": m["killed"], "score": m["score"]} for t, m in mutation.items()},
        "llm_usage": usage, "llm_cost_usd_estimate": _cost(model, usage),
        "timings_sec": run.get("timings_sec", {}),
    }
    (run_dir / "metrics.json").write_text(json.dumps(metrics, indent=1))

    L = []
    base = run.get("base", {})
    L += [f"# Task Factory run report: {run.get('repo', cfg.repo.slug)}", "",
          f"- Base: `{base.get('ref')}` = `{base.get('commit')}` ({base.get('date')})",
          f"- Environment image: `{run.get('environment_image')}`",
          f"- Model: `{model}`; factory {run.get('factory_version')}",
          f"- Started {run.get('started_at')}, finished {run.get('finished_at')}",
          f"- Baseline: {metrics['baseline']['collected']} tests collected, "
          f"{metrics['baseline']['pass_to_pass']} pass in every clean run (these are pass_to_pass)", ""]

    L += ["## Tasks", "", "| Task | Category | Feature tests | Solution lines | Repair rounds | nop | oracle | Mutants killed |",
          "|---|---|---|---|---|---|---|---|"]
    out_by_task = {o["task"]: o for o in outcomes if o.get("task")}
    for t in tasks:
        m = (out_by_task.get(t) or {}).get("metrics", {})
        mu = mutation.get(t)
        nop, ora = val.get((t, "nop"), {}), val.get((t, "oracle"), {})
        killed = f"{mu['killed']}/{mu['mutants']}" if mu else "-"
        L.append(f"| `{t}` | {m.get('category', '')} | {m.get('fail_to_pass', '')} | {m.get('solution_lines_changed', '')} | "
                 f"{m.get('repair_rounds', '')} | {nop.get('reward')} {'✓' if nop.get('ok') else '✗'} | "
                 f"{ora.get('reward')} {'✓' if ora.get('ok') else '✗'} | {killed} |")
    L.append("")
    for t in tasks:
        slug = t.split("-", 1)[1] if "-" in t else t
        i = by_idea.get(slug, {})
        if i:
            L.append(f"- **{t}**: {i.get('title')}. {i.get('user_story', '')}")
    L.append("")

    L += ["## Validation matrix (Harbor 0.25)", "",
          "| Task | Agent | Reward | Expected | Result | Seconds |", "|---|---|---|---|---|---|"]
    for v in validation:
        L.append(f"| `{v['task']}` | {v['agent']} | {v['reward']} | {v['expected']} | "
                 f"{'OK' if v['ok'] else 'MISMATCH'} | {v['seconds']} |")
    L.append("")

    L += ["## Mutation testing", "",
          "Each mutant is the reference solution with one deliberate defect, graded exactly like a Harbor trial. "
          "Killed = reward below 1.0.", ""]
    for t, mu in mutation.items():
        kinds = ", ".join(f"{label} {mu['by_kind'][k]['killed']}/{mu['by_kind'][k]['mutants']}"
                          for k, label in (("hunk_drop", "hunk drops"), ("operator", "operator flips"),
                                           ("deletion", "statement deletions")) if k in mu["by_kind"])
        L.append(f"- `{t}`: {mu['killed']}/{mu['mutants']} killed (score {mu['score']}); {kinds}; "
                 f"{len(mu.get('equivalent', []))} equivalent hunk drops (docstrings, type annotations or @overload stubs only) not counted")
        for s in mu["survivors"]:
            L.append(f"  - survived: {s}")
    L.append("")

    prof_path = run_dir / "profile.json"
    if prof_path.exists():
        prof = json.loads(prof_path.read_text())
        pr = prof["profile"]
        L += ["## Repository profile", "",
              f"Source: **{prof['source']}** ({'written in the config' if prof['source'] == 'config' else 'derived by the model from the repository'}).",
              f"Users: {pr['users']}. Test helpers: {pr['test_helpers']}. "
              f"Typical interactions: {', '.join(pr['interaction_examples'])}.", "",
              "Variation categories:", ""]
        L += [f"- `{c['id']}`: {c['help']}" for c in pr["categories"]]
        L.append("")

    L += ["## Ideation and selection", "",
          f"{len(ideas)} ideas proposed, {len(selection.get('rejected', []))} rejected by the screens, "
          f"{len(selection.get('selected', []))} selected (one per category).", ""]
    for r in selection.get("rejected", []):
        L.append(f"- rejected `{r['slug']}`: {'; '.join(r['reasons'])}")
    vc = selection.get("variation_check", {})
    if vc:
        L.append(f"- variation check: distinct = {vc.get('distinct')}; overlapping pairs: {vc.get('overlapping_pairs') or 'none'}")
    for s in selection.get("swaps", []):
        L.append(f"- swapped `{s['out']}` for `{s['in']}` ({s['reason']})")
    L.append("")

    redo = run.get("reinstruct")
    if redo:
        L += ["## Instruction stage re-run", "",
              f"On {redo['at']} the instruct + review stage was re-run for all packaged tasks with an updated "
              f"prompt ({redo['reason']}). Implementations, tests and patches were not touched; the earlier "
              f"drafts and reviews are kept in work/<idea>/ next to the new ones (prefix `v2-`).", ""]
    L += ["## Failures and automatic repairs", ""]
    failed = [o for o in outcomes if not o["ok"]]
    if not failed and not repairs:
        L.append("None.")
    for o in failed:
        L.append(f"- task `{o['slug']}` dropped: {o['error']}")
    for slug, round_name, problems in repairs:
        L.append(f"- `{slug}` {round_name} failed and was sent back to the agent: {'; '.join(problems)[:400]}")
    L.append("")
    manual = run_dir / "evidence" / "MANUAL_FIXES.md"
    L += ["## Manual fixes", "", manual.read_text().strip() if manual.exists() else
          "None. Every file in tasks/ was written by the pipeline.", ""]

    L += ["## Model usage", "", "| Stage | Requests | Input | Output | Cache write | Cache read |", "|---|---|---|---|---|---|"]
    for stage, row in usage.items():
        L.append(f"| {stage} | {row['requests']} | {row['input']:,} | {row['output']:,} | {row['cache_write']:,} | {row['cache_read']:,} |")
    if metrics["llm_cost_usd_estimate"] is not None:
        L.append(f"\nEstimated cost: ${metrics['llm_cost_usd_estimate']} (list prices; check current pricing).")
    L += ["", "## Timings (seconds)", ""] + [f"- {k}: {v}" for k, v in metrics["timings_sec"].items()]

    path = run_dir / "REPORT.md"
    path.write_text("\n".join(L) + "\n")
    return path
