"""Command line: python -m factory <command> ...

  run       full pipeline (needs ANTHROPIC_API_KEY): ideas -> 5 validated Harbor tasks + evidence
  selftest  model-free check of the machinery on a hand-written fixture task
  validate  Harbor nop/oracle matrix for any folder of tasks
  mutate    mutation testing for the tasks of a run
  report    rebuild REPORT.md / metrics.json for a run
  reinstruct re-run only instruct + review for a run's tasks (then validate + mutate)
  export    copy a run into output/ (the submission folder) and scan it for secrets
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

# Defaults are relative to the current directory, not to this file: when the factory runs in
# its Docker image with the project mounted at the same absolute path as on the host, every
# path it hands to Docker (bind mounts for sandboxes and Harbor) is then valid on the host too.
PROJECT_ROOT = Path.cwd()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m factory", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(p, run_default: str):
        p.add_argument("--config", default=str(PROJECT_ROOT / "configs" / "click.toml"))
        p.add_argument("--run-dir", default=str(PROJECT_ROOT / "runs" / run_default))
        p.add_argument("--work-dir", default=str(PROJECT_ROOT / "work"), help="where the repository clone lives")

    p = sub.add_parser("run", help="run the whole pipeline")
    common(p, "latest")
    p.add_argument("--no-mutation", action="store_true")

    p = sub.add_parser("selftest", help="model-free check on a fixture task")
    common(p, "selftest")

    p = sub.add_parser("validate", help="Harbor nop/oracle for every task in a folder")
    p.add_argument("tasks", help="folder containing task folders")
    p.add_argument("--evidence", help="where to write results (default: <tasks>/../evidence)")
    p.add_argument("--workers", type=int, default=2)

    p = sub.add_parser("mutate", help="mutation testing for a run's tasks")
    common(p, "latest")

    p = sub.add_parser("report", help="rebuild the run report")
    common(p, "latest")

    p = sub.add_parser("reinstruct", help="re-run instruct + review for a run's tasks, then validate and mutate")
    common(p, "latest")
    p.add_argument("--reason", required=True, help="recorded in the report")

    p = sub.add_parser("export", help="copy a run into the submission folder and scan it for secrets")
    p.add_argument("--run-dir", required=True)
    p.add_argument("--dest", default=str(PROJECT_ROOT / "output"))

    a = ap.parse_args(argv)

    from .pipeline import Pipeline, load_env, setup_logging

    if a.cmd == "export":
        from .export import export
        load_env(PROJECT_ROOT)  # so the scan can also look for the exact key value
        res = export(Path(a.run_dir).resolve(), Path(a.dest).resolve())
        print(f"Exported to {res['dest']} ({res['bytes'] / 1e6:.1f} MB)")
        if res["secret_findings"]:
            print("POSSIBLE SECRETS FOUND - do not publish until fixed:")
            for f in res["secret_findings"]:
                print("  " + f)
            return 1
        print("Secret scan: clean")
        return 0

    if a.cmd == "validate":
        from .validate import validate_tasks
        tasks = Path(a.tasks).resolve()
        evidence = Path(a.evidence).resolve() if a.evidence else tasks.parent / "evidence"
        evidence.mkdir(parents=True, exist_ok=True)
        dirs = sorted(p for p in tasks.iterdir() if (p / "task.toml").exists())
        results = validate_tasks(dirs, evidence, workers=a.workers)
        for r in results:
            print(f"{r['task']:50} {r['agent']:7} reward={r['reward']} expected={r['expected']} "
                  f"{'OK' if r['ok'] else 'MISMATCH'}")
        return 0 if all(r["ok"] for r in results) else 1

    from .config import Config
    cfg = Config.load(a.config)
    run_dir = Path(a.run_dir).resolve()
    setup_logging(run_dir)
    load_env(PROJECT_ROOT)
    pipe = Pipeline(cfg, run_dir, Path(a.work_dir))

    if a.cmd == "run":
        path = pipe.run(mutation=not a.no_mutation)
        print(f"\nReport: {path}")
        return 0

    if a.cmd == "selftest":
        return selftest(pipe)

    if a.cmd == "mutate":
        pipe.setup()
        pipe.mutate()
        print(f"\nReport: {pipe.finish()}")
        return 0

    if a.cmd == "reinstruct":
        pipe.setup()
        pipe.reinstruct(a.reason)
        pipe.validate()
        pipe.mutate()
        print(f"\nReport: {pipe.finish()}")
        return 0

    if a.cmd == "report":
        print(f"Report: {pipe.finish()}")
        return 0
    return 2


def selftest(pipe) -> int:
    """Fixture task through verify -> package -> Harbor nop/oracle -> mutation. No model calls."""
    import logging

    from . import selftest as fx
    from .package import TaskRecord, write_task
    from .verify import verify

    log = logging.getLogger("factory")
    pipe.setup()
    wt = pipe.repo.worktree(pipe.run_dir / "work" / "fixture" / "repo")
    repo_cfg = pipe.cfg.repo
    fx.write_fixture(wt, repo_cfg.source_dirs[0], repo_cfg.test_dir, repo_cfg.import_name)
    fixture_tests, fixture_instruction = fx.fixture_texts(repo_cfg.import_name)
    sol = pipe.repo.diff(wt, exclude=[pipe.cfg.repo.test_dir])
    tst = pipe.repo.diff(wt, include=[pipe.cfg.repo.test_dir])
    v = verify(pipe.sandbox, pipe.baseline, sol, tst, repeats=2)
    log.info("fixture verification: %s %s", "PASS" if v.ok else "FAIL", v.problems)
    if not v.ok:
        return 1
    rec = TaskRecord(task_id=f"{pipe.cfg.repo.name}-selftest-format-count", slug="selftest-format-count",
                     title=f"Add {repo_cfg.import_name}.{fx.MODULE}.format_count", category="selftest",
                     instruction=fixture_instruction,
                     solution_patch=sol, test_patch=tst, fail_to_pass=v.fail_to_pass,
                     pass_to_pass=pipe.baseline.pass_to_pass,
                     new_test_files={fx.test_path(repo_cfg.test_dir): fixture_tests})
    write_task(pipe.cfg, pipe.repo.commit, pipe.sandbox.dockerfile(), pipe.sandbox.base_image, rec, pipe.tasks_dir)
    results = pipe.validate()
    summaries = pipe.mutate()
    print(f"\nReport: {pipe.finish()}")
    ok = all(r["ok"] for r in results) and all(s["killed"] == s["mutants"] for s in summaries)
    print("SELFTEST", "PASSED" if ok else "FAILED", json.dumps(
        {"harbor": {f"{r['task']}:{r['agent']}": r["reward"] for r in results},
         "mutation": {s["task"]: f"{s['killed']}/{s['mutants']}" for s in summaries}}))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
