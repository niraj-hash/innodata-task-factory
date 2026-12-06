"""The end-to-end run: snapshot -> ideate -> screen/select -> implement+verify -> instruct+review
-> package -> Harbor validation -> mutation testing -> report.

Every stage writes its output under the run directory and is skipped on a re-run when that
output already exists, so an interrupted run resumes where it stopped.
"""

from __future__ import annotations

import json
import logging
import os
import platform
import shutil
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from . import __version__, prompts, report
from .config import Config
from .llm import LLM
from .models import FeatureIdea, IdeaBatch, RepoProfile
from .mutate import run_mutation
from .package import TaskRecord, write_task
from .repo import Repo
from .sandbox import Sandbox
from .stages import (ImplResult, config_profile, derive_profile, implement, ideate, instruct, screen, select,
                     variation_check)
from .validate import validate_tasks
from .verify import Baseline, snapshot

log = logging.getLogger("factory")


def setup_logging(run_dir: Path) -> None:
    run_dir.mkdir(parents=True, exist_ok=True)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(message)s", "%H:%M:%S")
    root = logging.getLogger("factory")
    root.setLevel(logging.INFO)
    root.handlers.clear()
    for h in (logging.StreamHandler(), logging.FileHandler(run_dir / "pipeline.log")):
        h.setFormatter(fmt)
        root.addHandler(h)


def load_env(project_root: Path) -> None:
    """Read KEY=VALUE lines from .env (never printed, never written anywhere)."""
    env = project_root / ".env"
    if not env.exists():
        return
    for line in env.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


@dataclass
class TaskOutcome:
    idea: FeatureIdea
    ok: bool
    task_dir: Path | None
    metrics: dict
    error: str = ""


class Pipeline:
    def __init__(self, cfg: Config, run_dir: Path, work_dir: Path):
        self.cfg = cfg
        self.run_dir = run_dir.resolve()
        self.tasks_dir = self.run_dir / "tasks"
        self.evidence_dir = self.run_dir / "evidence"
        self.repo = Repo(cfg.repo, work_dir)
        self.sandbox: Sandbox | None = None
        self.upstream_sandbox: Sandbox | None = None
        self.baseline: Baseline | None = None
        self.llm: LLM | None = None
        self._profile: RepoProfile | None = None
        self._system: list[dict] | None = None
        self.timings: dict[str, float] = {}

    # ---------------------------------------------------------------- utils
    def _timed(self, name: str, fn, *a, **kw):
        t0 = time.time()
        try:
            return fn(*a, **kw)
        finally:
            self.timings[name] = round(self.timings.get(name, 0) + time.time() - t0, 1)

    def _save(self, name: str, data) -> None:
        (self.run_dir / name).write_text(json.dumps(data, indent=1, default=str))

    def _load(self, name: str):
        p = self.run_dir / name
        return json.loads(p.read_text()) if p.exists() else None

    # ---------------------------------------------------------------- setup
    def setup(self) -> None:
        commit = self.repo.ensure_clone()
        log.info("base commit %s (%s)", commit, self.cfg.repo.ref)
        self.sandbox = Sandbox(self.cfg, commit, self.run_dir / "scratch")
        self._timed("image", self.sandbox.resolve_base_image)
        self._timed("image", self.sandbox.build)
        log.info("environment image %s (from %s)", self.sandbox.image, self.sandbox.base_image)
        upstream_commit = self.repo.upstream_commit()
        self.upstream_sandbox = Sandbox(self.cfg, upstream_commit, self.run_dir / "scratch")
        self.upstream_sandbox.base_image = self.sandbox.base_image
        self._timed("image", self.upstream_sandbox.build)
        log.info("upstream image %s (%s)", self.upstream_sandbox.image, self.repo.upstream)
        bpath = self.run_dir / "baseline.json"
        if bpath.exists() and Baseline.load(bpath).commit == commit:
            self.baseline = Baseline.load(bpath)
        else:
            self.baseline = self._timed("baseline", snapshot, self.sandbox)
            self.baseline.save(bpath)
        log.info("baseline: %d tests collected, %d pass_to_pass", len(self.baseline.all_tests),
                 len(self.baseline.pass_to_pass))
        info = self._load("run.json") or {}
        info.update({
            "factory_version": __version__,
            "config": str(self.cfg.path),
            "repo": self.cfg.repo.slug,
            "base": self.repo.commit_info(),
            "environment_image": self.sandbox.base_image,
            "upstream": {"branch": self.repo.upstream, "commit": upstream_commit},
            "model": self.cfg.model.name,
            "python": platform.python_version(),
            "host": platform.platform(),
        })
        info.setdefault("started_at", datetime.now(timezone.utc).isoformat(timespec="seconds"))
        self._save("run.json", info)

    def ensure_llm(self) -> None:
        if self.llm:
            return
        profile_dir = Path(os.environ.get("ANTHROPIC_CONFIG_DIR", Path.home() / ".config" / "anthropic"))
        if not (os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN") or profile_dir.exists()):
            raise SystemExit("No Claude API credentials: put ANTHROPIC_API_KEY in .env (see .env.example), "
                             "export it, or sign in with the Anthropic CLI (`ant auth login`).")
        self.llm = LLM(self.cfg.model, self.run_dir / "llm")
        r = self.repo
        ctx = prompts.repo_context(self.cfg.repo.slug, self.cfg.repo.ref, r.commit, r.source_bundle(),
                                   r.test_overview(), r.changelog_head(), r.docs_index(), r.upstream_summary())
        self._system = LLM.system(ctx)

    # -------------------------------------------------------------- profile
    def profile(self) -> RepoProfile:
        """The library's domain: from the config if it is complete, otherwise derived by the model."""
        if self._profile:
            return self._profile
        cached = self._load("profile.json")
        if cached:
            self._profile = RepoProfile.model_validate(cached["profile"])
            return self._profile
        if self.cfg.profile.complete():
            self._profile, source = config_profile(self.cfg), "config"
        else:
            self.ensure_llm()
            self._profile, source = self._timed("profile", derive_profile, self.llm, self.cfg, self._system), "derived"
        self._save("profile.json", {"source": source, "profile": self._profile.model_dump(mode="json")})
        log.info("profile (%s): %d categories: %s", source, len(self._profile.categories),
                 ", ".join(self._profile.ids()))
        return self._profile

    # ------------------------------------------------------- idea selection
    def ideas(self) -> list[FeatureIdea]:
        cached = self._load("ideas.json")
        if cached:
            return IdeaBatch.model_validate(cached).ideas
        profile = self.profile()
        self.ensure_llm()
        ideas = self._timed("ideate", ideate, self.llm, self.cfg, self._system, profile)
        self._save("ideas.json", IdeaBatch(ideas=ideas).model_dump(mode="json"))
        log.info("ideation: %d candidate ideas", len(ideas))
        return ideas

    def selection(self, ideas: list[FeatureIdea]) -> tuple[list[FeatureIdea], list[FeatureIdea]]:
        cached = self._load("selection.json")
        by_slug = {i.slug: i for i in ideas}
        if cached:
            return [by_slug[s] for s in cached["selected"]], [by_slug[s] for s in cached["reserves"]]
        kept, rejected = screen(ideas, self.repo, self.profile().ids())
        chosen, reserves = select(kept, self.cfg.factory.tasks)
        self.ensure_llm()
        check = variation_check(self.llm, self.cfg, self._system, chosen)
        swaps = []
        if not check.distinct:
            # Replace the second idea of each overlapping pair with the best reserve from a new category.
            for pair in check.overlapping_pairs:
                names = [p.strip() for p in pair.split(":")[0].split("<>")]
                victim = next((c for c in chosen if c.slug in names[1:]), None)
                used = {c.category for c in chosen}
                repl = next((r for r in reserves if r.category not in used), None)
                if victim and repl:
                    chosen[chosen.index(victim)] = repl
                    reserves.remove(repl)
                    reserves.append(victim)
                    swaps.append({"out": victim.slug, "in": repl.slug, "reason": pair})
        self._save("selection.json", {
            "selected": [c.slug for c in chosen],
            "reserves": [r.slug for r in reserves],
            "rejected": rejected,
            "variation_check": check.model_dump(mode="json"),
            "swaps": swaps,
        })
        log.info("selected: %s", ", ".join(f"{c.slug} [{c.category}]" for c in chosen))
        return chosen, reserves

    # --------------------------------------------------------- task making
    def make_task(self, idea: FeatureIdea) -> TaskOutcome:
        work = self.run_dir / "work" / idea.slug
        work.mkdir(parents=True, exist_ok=True)
        state_path = work / "state.json"
        task_id = f"{self.cfg.repo.name}-{idea.slug}"
        if state_path.exists():
            state = json.loads(state_path.read_text())
            if state.get("status") == "packaged" and (self.tasks_dir / task_id).exists():
                return TaskOutcome(idea, True, self.tasks_dir / task_id, state["metrics"])
        t0 = time.time()
        log.info("[%s] implementing (%s)", idea.slug, idea.category)
        impl: ImplResult = implement(self.llm, self.cfg, self._system, self.repo, self.sandbox,
                                     self.baseline, idea, work, self.profile())
        metrics = {
            "category": idea.category,
            "repair_rounds": impl.rounds,
            "agent_turns": impl.agent_turns,
            "agent_test_runs": impl.test_runs,
        }
        if not impl.ok:
            metrics["seconds"] = round(time.time() - t0, 1)
            state_path.write_text(json.dumps({"status": "failed", "stage": "implement", "error": impl.error,
                                              "metrics": metrics}, indent=1))
            log.warning("[%s] failed: %s", idea.slug, impl.error)
            return TaskOutcome(idea, False, None, metrics, impl.error)

        # Novelty: the hidden tests must not pass on upstream's current branch either.
        up = self.upstream_sandbox.run_suite([impl.test_patch])
        f2p = impl.verification.fail_to_pass
        upstream_passing = [t for t in f2p if up.tests.get(t) == "passed"]
        (work / "upstream_check.json").write_text(json.dumps({
            "upstream_commit": self.upstream_sandbox.commit, "apply_error": up.apply_error,
            "outcomes": {t: up.tests.get(t, "missing") for t in f2p}}, indent=1))
        metrics["upstream_feature_tests_passing"] = len(upstream_passing)
        if upstream_passing:
            err = f"{len(upstream_passing)} feature tests already pass on {self.repo.upstream}: feature exists upstream"
            metrics["seconds"] = round(time.time() - t0, 1)
            state_path.write_text(json.dumps({"status": "failed", "stage": "upstream", "error": err,
                                              "metrics": metrics}, indent=1))
            log.warning("[%s] %s", idea.slug, err)
            return TaskOutcome(idea, False, None, metrics, err)

        log.info("[%s] writing instruction", idea.slug)
        ins = instruct(self.llm, self.cfg, self._system, idea, impl, work)
        metrics.update({"review_rounds": len(ins.reviews), "review_fair": ins.fair})
        if not ins.fair:
            metrics["seconds"] = round(time.time() - t0, 1)
            state_path.write_text(json.dumps({"status": "failed", "stage": "instruct",
                                              "error": ins.rejected_reason, "metrics": metrics}, indent=1))
            log.warning("[%s] rejected at review: %s", idea.slug, ins.rejected_reason)
            return TaskOutcome(idea, False, None, metrics, ins.rejected_reason)

        sol_lines = [l for l in impl.solution_patch.splitlines() if l[:1] in "+-" and l[:3] not in ("+++", "---")]
        metrics.update({
            "fail_to_pass": len(impl.verification.fail_to_pass),
            "pass_to_pass": len(self.baseline.pass_to_pass),
            "solution_lines_changed": len(sol_lines),
            "solution_files": sorted({l[6:] for l in impl.solution_patch.splitlines() if l.startswith("+++ b/")}),
            "instruction_words": len(ins.instruction.split()),
            "seconds": round(time.time() - t0, 1),
        })
        rec = TaskRecord(
            task_id=task_id, slug=idea.slug, title=idea.title, category=idea.category,
            instruction=ins.instruction, solution_patch=impl.solution_patch, test_patch=impl.test_patch,
            fail_to_pass=impl.verification.fail_to_pass, pass_to_pass=self.baseline.pass_to_pass,
            new_test_files=impl.new_test_files,
            extra_metadata={"model": self.cfg.model.name, "difficulty": idea.size,
                            "interactions": idea.interactions},
        )
        task_dir = write_task(self.cfg, self.repo.commit, self.sandbox.dockerfile(), self.sandbox.base_image,
                              rec, self.tasks_dir)
        state_path.write_text(json.dumps({"status": "packaged", "task_dir": str(task_dir), "metrics": metrics}, indent=1))
        log.info("[%s] packaged -> %s", idea.slug, task_dir.name)
        return TaskOutcome(idea, True, task_dir, metrics)

    def produce(self, selected: list[FeatureIdea], reserves: list[FeatureIdea]) -> list[TaskOutcome]:
        k = self.cfg.factory.tasks
        done: list[TaskOutcome] = []
        failed: list[TaskOutcome] = []
        queue = list(selected)
        reserves = list(reserves)
        while queue:
            with ThreadPoolExecutor(max_workers=min(self.cfg.factory.workers, len(queue))) as pool:
                results = list(pool.map(self.make_task, queue))
            for r in results:
                (done if r.ok else failed).append(r)
            queue = []
            used = {r.idea.category for r in done}
            while len(done) + len(queue) < k and reserves:
                pick = next((x for x in reserves if x.category not in used and
                             x.category not in {q.category for q in queue}), reserves[0])
                reserves.remove(pick)
                queue.append(pick)
                log.info("replacement: %s [%s]", pick.slug, pick.category)
        self._save("outcomes.json", [
            {"slug": o.idea.slug, "ok": o.ok, "task": o.task_dir.name if o.task_dir else None,
             "error": o.error, "metrics": o.metrics} for o in done + failed])
        return done

    # ------------------------------------------------------- re-instruct
    def reinstruct(self, reason: str) -> list[str]:
        """Re-run only instruct + review for every packaged task, from its saved patches and the
        implementing agent's final summary. Implementations and tests are not touched."""
        from .stages import ImplResult
        from .verify import Verification

        self.ensure_llm()
        ideas = {i.slug: i for i in self.ideas()}
        done = []
        for state_path in sorted((self.run_dir / "work").glob("*/state.json")):
            state = json.loads(state_path.read_text())
            if state.get("status") != "packaged":
                continue
            work = state_path.parent
            slug = work.name
            task_dir = Path(state["task_dir"])
            summary = ""
            for line in (work / "agent_transcript.jsonl").read_text().splitlines():
                rec = json.loads(line)
                if rec["kind"] == "assistant":
                    summary = rec["data"]
            tests_dir = task_dir / "tests" / "feature_tests"
            impl = ImplResult(
                ok=True,
                solution_patch=(task_dir / "solution" / "solution.patch").read_text(),
                test_patch=(task_dir / "tests" / "test.patch").read_text(),
                new_test_files={f"{self.cfg.repo.test_dir}/{p.name}": p.read_text()
                                for p in sorted(tests_dir.glob("test_*.py"))},
                summary=summary,
                verification=Verification(ok=True, fail_to_pass=json.loads(
                    (task_dir / "tests" / "fail_to_pass.json").read_text())),
            )
            old = (task_dir / "instruction.md").read_text()
            (work / "v1-instruction-final.md").write_text(old)
            log.info("[%s] re-writing instruction", slug)
            ins = instruct(self.llm, self.cfg, self._system, ideas[slug], impl, work, prefix="v2-")
            if not ins.fair:
                log.warning("[%s] new instruction not judged fair; keeping the earlier one", slug)
                continue
            (task_dir / "instruction.md").write_text(ins.instruction.strip() + "\n")
            state["metrics"].update({"review_rounds": len(ins.reviews), "review_fair": ins.fair,
                                     "instruction_words": len(ins.instruction.split())})
            state_path.write_text(json.dumps(state, indent=1))
            outcomes = self._load("outcomes.json") or []
            for o in outcomes:
                if o["slug"] == slug:
                    o["metrics"] = state["metrics"]
            self._save("outcomes.json", outcomes)
            done.append(slug)
        info = self._load("run.json") or {}
        info["reinstruct"] = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "reason": reason,
                              "tasks": done}
        self._save("run.json", info)
        return done

    # ------------------------------------------------------------- checks
    def validate(self) -> list[dict]:
        task_dirs = sorted(p for p in self.tasks_dir.iterdir() if (p / "task.toml").exists())
        self.evidence_dir.mkdir(parents=True, exist_ok=True)
        results = self._timed("harbor", validate_tasks, task_dirs, self.evidence_dir, workers=2)
        for r in results:
            log.info("harbor %-7s %-45s reward=%s expected=%s %s", r["agent"], r["task"], r["reward"],
                     r["expected"], "OK" if r["ok"] else "MISMATCH")
        return results

    def mutate(self) -> list[dict]:
        out_dir = self.evidence_dir / "mutation"
        out_dir.mkdir(parents=True, exist_ok=True)
        summaries = []
        for task_dir in sorted(p for p in self.tasks_dir.iterdir() if (p / "task.toml").exists()):
            s = self._timed("mutation", run_mutation, self.repo, self.sandbox, task_dir,
                            self.run_dir / "scratch" / f"mut-{task_dir.name}", self.cfg.repo.source_dirs,
                            self.cfg.factory.mutants_per_task, self.cfg.factory.seed, self.cfg.factory.workers)
            (out_dir / f"{task_dir.name}.json").write_text(json.dumps(s, indent=1))
            log.info("mutation %-45s killed %s/%s", task_dir.name, s["killed"], s["mutants"])
            summaries.append(s)
            shutil.rmtree(self.run_dir / "scratch" / f"mut-{task_dir.name}", ignore_errors=True)
        return summaries

    def finish(self) -> Path:
        info = self._load("run.json") or {}
        info["finished_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        # Accumulate across resumed runs.
        timings = info.get("timings_sec", {})
        for k, v in self.timings.items():
            timings[k] = round(timings.get(k, 0) + v, 1)
        info["timings_sec"] = timings
        self.timings = {}
        if self.llm:
            usage = info.get("llm_usage", {})
            for stage, row in self.llm.ledger.rows.items():
                prev = usage.get(stage, {})
                usage[stage] = {k: prev.get(k, 0) + v for k, v in row.items()}
            info["llm_usage"] = usage
            self.llm.ledger.rows = {}
        self._save("run.json", info)
        return report.write(self.cfg, self.run_dir)

    # ---------------------------------------------------------------- run
    def run(self, mutation: bool = True) -> Path:
        self.setup()
        ideas = self.ideas()
        selected, reserves = self.selection(ideas)
        self.ensure_llm()
        self._timed("tasks", self.produce, selected, reserves)
        self.validate()
        if mutation:
            self.mutate()
        return self.finish()
