"""The model-driven stages: profile, ideate, select, implement (with verification loop), instruct + review."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from pathlib import Path

from . import prompts
from .agent_tools import TOOLS, Workspace
from .config import Config
from .llm import LLM, LLMError
from .models import FeatureIdea, IdeaBatch, RepoProfile, TaskReview, VariationCheck
from .repo import Repo
from .sandbox import Sandbox
from .verify import Baseline, Verification, verify

log = logging.getLogger("factory")


# ------------------------------------------------------------------ profile
def derive_profile(llm: LLM, cfg: Config, system: list[dict]) -> RepoProfile:
    """Ask the model for the library's domain (users, test helpers, variation categories).

    Fields set in the config's [profile] win over the derived ones, so a person can pin any part."""
    derived = llm.structured("profile", system, prompts.PROFILE_PROMPT.format(k="6-9"), RepoProfile,
                             cfg.model.effort_ideate)
    pinned = {k: v for k, v in vars(cfg.profile).items() if v}
    return RepoProfile.model_validate({**derived.model_dump(mode="json"), **pinned})


def config_profile(cfg: Config) -> RepoProfile:
    return RepoProfile.model_validate(vars(cfg.profile))


# ----------------------------------------------------------------- ideation
def ideate(llm: LLM, cfg: Config, system: list[dict], profile: RepoProfile) -> list[FeatureIdea]:
    batch = llm.structured(
        "ideate",
        system + [{"type": "text", "text": prompts.IDEATE_ROLE}],
        prompts.ideate_prompt(cfg.factory.candidates, profile),
        IdeaBatch,
        cfg.model.effort_ideate,
    )
    return batch.ideas


@dataclass
class Selection:
    selected: list[FeatureIdea]
    reserves: list[FeatureIdea]
    rejected: list[dict]
    variation: dict = field(default_factory=dict)


def _jaccard(a: set, b: set) -> float:
    return len(a & b) / len(a | b) if a | b else 0.0


def screen(ideas: list[FeatureIdea], repo: Repo, categories: list[str] | None = None) -> tuple[list[FeatureIdea], list[dict]]:
    """Hard filters. Every rejection is recorded with its reason."""
    kept, rejected, seen = [], [], set()
    for idea in ideas:
        reasons = []
        if categories and idea.category not in categories:
            reasons.append(f"unknown category ({idea.category})")
        if idea.is_bug_fix:
            reasons.append("bug fix")
        if idea.already_supported:
            reasons.append("already supported at the base commit")
        if idea.size == "large":
            reasons.append("too large")
        if idea.realism < 3:
            reasons.append(f"low realism ({idea.realism})")
        if idea.slug in seen:
            reasons.append("duplicate slug")
        hits = [repo.symbol_status(s) for s in idea.new_identifiers if s.isidentifier() and len(s) > 3]
        upstream = [h for h in hits if h["added_upstream"]]
        if upstream:
            reasons.append("upstream already added: " + ", ".join(h["symbol"] for h in upstream))
        if reasons:
            rejected.append({"slug": idea.slug, "title": idea.title, "reasons": reasons})
        else:
            kept.append(idea)
            seen.add(idea.slug)
    return kept, rejected


def select(ideas: list[FeatureIdea], k: int) -> tuple[list[FeatureIdea], list[FeatureIdea]]:
    """Greedy pick: highest realism first, one per category, low overlap in files and identifiers."""
    order = sorted(ideas, key=lambda i: (-i.realism, i.size != "medium", i.slug))
    chosen: list[FeatureIdea] = []
    for max_overlap in (0.34, 0.5, 1.01):
        for idea in order:
            if len(chosen) >= k or idea in chosen:
                continue
            if any(c.category == idea.category for c in chosen):
                continue
            too_close = any(
                _jaccard(set(idea.modules), set(c.modules)) >= max_overlap and
                _jaccard(set(idea.new_identifiers), set(c.new_identifiers)) > 0
                for c in chosen
            )
            if not too_close:
                chosen.append(idea)
    reserves = [i for i in order if i not in chosen]
    # Reserves from unused categories first, so a replacement keeps the set diverse.
    used = {c.category for c in chosen}
    reserves.sort(key=lambda i: (i.category in used, -i.realism))
    return chosen, reserves


def variation_check(llm: LLM, cfg: Config, system: list[dict], ideas: list[FeatureIdea]) -> VariationCheck:
    text = "\n\n".join(
        f"[{i.slug}] ({i.category}) {i.title}\n" + "\n".join(f"- {b}" for b in i.behaviors) for i in ideas)
    return llm.structured("variation", system, prompts.SELECT_VARIATION_PROMPT.format(ideas=text),
                          VariationCheck, cfg.model.effort_review)


# ----------------------------------------------------------- implementation
@dataclass
class ImplResult:
    ok: bool
    solution_patch: str = ""
    test_patch: str = ""
    new_test_files: dict[str, str] = field(default_factory=dict)
    summary: str = ""
    verification: Verification | None = None
    rounds: int = 0
    agent_turns: int = 0
    test_runs: int = 0
    error: str = ""


def implement(llm: LLM, cfg: Config, system: list[dict], repo: Repo, sandbox: Sandbox, baseline: Baseline,
              idea: FeatureIdea, work: Path, profile: RepoProfile) -> ImplResult:
    worktree = repo.worktree(work / "repo")
    test_file = f"{cfg.repo.test_dir}/test_{idea.slug.replace('-', '_')}.py"
    ws = Workspace(worktree, cfg.repo.source_dirs, cfg.repo.test_dir, sandbox)
    role = prompts.IMPLEMENT_ROLE.format(
        source_dirs=", ".join(cfg.repo.source_dirs), test_file=test_file, source_dir=cfg.repo.source_dirs[0],
        package=cfg.repo.import_name, test_helpers=profile.test_helpers, test_dir=cfg.repo.test_dir)
    session = llm.agent("implement", system + [{"type": "text", "text": role}], TOOLS, ws.handlers(),
                        cfg.model.effort_implement, work / "agent_transcript.jsonl")
    res = ImplResult(ok=False)
    try:
        res.summary = session.run(prompts.implement_prompt(idea), cfg.factory.max_agent_turns)
        for round_no in range(cfg.factory.max_repair_rounds + 1):
            res.rounds = round_no + 1
            res.solution_patch = repo.diff(worktree, exclude=[cfg.repo.test_dir])
            res.test_patch = repo.diff(worktree, include=[cfg.repo.test_dir])
            changed = repo.changed_files(worktree)
            res.new_test_files = {
                p: (worktree / p).read_text() for s, p in changed
                if p.startswith(cfg.repo.test_dir + "/") and s == "A"}
            v = verify(sandbox, baseline, res.solution_patch, res.test_patch, cfg.factory.oracle_repeats)
            res.verification = v
            (work / f"verification-{round_no + 1}.json").write_text(json.dumps(
                {"ok": v.ok, "problems": v.problems, "fail_to_pass": v.fail_to_pass, "at_base": v.at_base,
                 "with_solution": v.with_solution, "logs": v.logs}, indent=1))
            log.info("[%s] verification round %d: %s", idea.slug, round_no + 1,
                     "PASS" if v.ok else "; ".join(v.problems)[:300])
            if v.ok:
                res.ok = True
                break
            if round_no == cfg.factory.max_repair_rounds:
                res.error = "verification failed after repair rounds: " + "; ".join(v.problems)[:500]
                break
            res.summary = session.run(prompts.REPAIR_PROMPT.format(feedback=v.feedback()),
                                      cfg.factory.max_agent_turns)
    except LLMError as exc:
        res.error = f"{type(exc).__name__}: {exc}"
    res.agent_turns, res.test_runs = session.turns, ws.test_runs
    return res


# ---------------------------------------------------------- instruction
@dataclass
class InstructResult:
    instruction: str
    reviews: list[dict]
    fair: bool
    rejected_reason: str = ""


def _unfence(text: str) -> str:
    t = text.strip()
    if t.startswith("```") and t.endswith("```"):
        t = t.split("\n", 1)[1].rsplit("```", 1)[0]
    return t.strip()


def instruct(llm: LLM, cfg: Config, system: list[dict], idea: FeatureIdea, impl: ImplResult, work: Path,
             max_rounds: int = 2, prefix: str = "") -> InstructResult:
    tests = "\n\n".join(f"# {p}\n{c}" for p, c in impl.new_test_files.items())
    writer = system + [{"type": "text", "text": prompts.INSTRUCT_ROLE}]
    base_prompt = prompts.instruct_prompt(idea, impl.summary, impl.solution_patch, tests, cfg.repo.import_name)
    instruction = _unfence(llm.text("instruct", writer, base_prompt, cfg.model.effort_review))
    reviews = []
    fair = False
    for i in range(max_rounds + 1):
        (work / f"{prefix}instruction-draft-{i + 1}.md").write_text(instruction)
        review = llm.structured("review", system + [{"type": "text", "text": prompts.REVIEW_ROLE}],
                                prompts.review_prompt(instruction, impl.solution_patch, tests),
                                TaskReview, cfg.model.effort_review)
        reviews.append(review.model_dump(mode="json"))
        if review.is_bug_fix:
            return InstructResult(instruction, reviews, False, "reviewer: this is a bug fix")
        fair = review.fair and not review.leaks_solution
        if fair or i == max_rounds:
            break
        if review.revised_instruction.strip():
            instruction = _unfence(review.revised_instruction)
        else:
            notes = "\n".join(f"- {x}" for x in review.unspecified_assertions + review.issues)
            instruction = _unfence(llm.text("instruct", writer, base_prompt + (
                "\n\nA reviewer found these problems in an earlier draft. Write a corrected instruction.md "
                f"that fixes all of them:\n{notes}\n\nEarlier draft:\n{instruction}"), cfg.model.effort_review))
    (work / f"{prefix}reviews.json").write_text(json.dumps(reviews, indent=1))
    return InstructResult(instruction, reviews, fair, "" if fair else "reviewer still finds the instruction unfair")
