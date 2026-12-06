"""Independent checks of a candidate task, run in the same Docker image Harbor will use.

Nothing here trusts the model: fail_to_pass and pass_to_pass are measured, never declared.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from .sandbox import Sandbox


@dataclass
class Baseline:
    commit: str
    all_tests: list[str]          # every test id collected at the base commit
    pass_to_pass: list[str]       # passed in every baseline run (flaky or failing tests excluded)
    excluded: dict[str, list[str]]  # outcome -> ids left out of pass_to_pass

    def save(self, path: Path) -> None:
        path.write_text(json.dumps(self.__dict__, indent=1))

    @staticmethod
    def load(path: Path) -> "Baseline":
        return Baseline(**json.loads(path.read_text()))


def snapshot(sandbox: Sandbox, runs: int = 2) -> Baseline:
    """Run the untouched suite several times; only tests that pass every time are regression tests."""
    results = [sandbox.run_suite([]) for _ in range(runs)]
    for r in results:
        if r.results is None:
            raise RuntimeError(f"baseline test run did not finish:\n{r.log}")
    all_ids = sorted(set().union(*(r.tests.keys() for r in results)))
    p2p = [t for t in all_ids if all(r.tests.get(t) == "passed" for r in results)]
    excluded: dict[str, list[str]] = {}
    for t in all_ids:
        if t not in p2p:
            outcome = "/".join(sorted({r.tests.get(t, "missing") for r in results}))
            excluded.setdefault(outcome, []).append(t)
    return Baseline(commit=sandbox.commit, all_tests=all_ids, pass_to_pass=p2p, excluded=excluded)


@dataclass
class Verification:
    ok: bool
    problems: list[str] = field(default_factory=list)
    fail_to_pass: list[str] = field(default_factory=list)
    at_base: dict[str, str] = field(default_factory=dict)        # new test id -> outcome without the feature
    with_solution: list[dict[str, str]] = field(default_factory=list)  # one dict per oracle repeat
    logs: dict[str, str] = field(default_factory=dict)

    def feedback(self) -> str:
        """Text sent back to the implementing agent when verification fails."""
        lines = ["Independent verification in a clean container FAILED:"]
        lines += [f"- {p}" for p in self.problems]
        for name, log in self.logs.items():
            lines.append(f"\n--- pytest output ({name}) ---\n{log}")
        return "\n".join(lines)


def verify(sandbox: Sandbox, baseline: Baseline, solution_patch: str, test_patch: str,
           repeats: int = 3) -> Verification:
    v = Verification(ok=False)
    if not test_patch.strip():
        v.problems.append("No new test files were added under tests/.")
        return v
    if not solution_patch.strip():
        v.problems.append("No source changes outside tests/ were made.")
        return v

    known = set(baseline.all_tests)
    p2p = baseline.pass_to_pass

    # 1. Reference solution + hidden tests. The new test ids are measured here.
    r1 = sandbox.run_suite([solution_patch, test_patch])
    if r1.apply_error:
        v.problems.append(f"solution.patch + test.patch do not apply to the base commit: {r1.apply_error.strip()[:500]}")
        return v
    if r1.results is None:
        v.problems.append("pytest did not finish with the solution and new tests applied.")
        v.logs["solution run 1"] = r1.log
        return v
    new_ids = sorted(t for t in r1.tests if t not in known)
    if not new_ids:
        v.problems.append("The new test file(s) contain no collected tests.")
        v.logs["solution run 1"] = r1.log
        return v
    if r1.results.get("collect_errors"):
        v.problems.append(f"Collection errors with the solution applied: {r1.results['collect_errors']}")

    # 2. Hidden tests on the untouched code: every new test must fail (a test missing because
    #    its module cannot import a name that does not exist yet also counts as failing),
    #    and every existing test must still pass.
    r0 = sandbox.run_suite([test_patch])
    if r0.apply_error:
        v.problems.append(f"test.patch does not apply to the base commit: {r0.apply_error.strip()[:500]}")
        return v
    if r0.results is None:
        v.problems.append("pytest did not finish with only the new tests added.")
        v.logs["tests only"] = r0.log
        return v
    v.at_base = {t: r0.tests.get(t, "missing") for t in new_ids}
    passing_at_base = [t for t, o in v.at_base.items() if o not in ("failed", "error", "missing")]
    if passing_at_base:
        v.problems.append(
            "These new tests do not fail on the original code, so they do not test the new feature "
            "(rewrite or delete them): " + ", ".join(passing_at_base[:20]))
    broken = [t for t in p2p if r0.tests.get(t) != "passed"]
    if broken:
        v.problems.append(f"Adding only the new test files breaks {len(broken)} existing tests, e.g. {broken[:5]}")

    # 3. Repeat the solved run to catch flaky tests.
    runs = [r1] + [sandbox.run_suite([solution_patch, test_patch]) for _ in range(max(0, repeats - 1))]
    for i, r in enumerate(runs, start=1):
        if r.results is None:
            v.problems.append(f"Run {i}: pytest did not finish with the solution applied.")
            v.logs[f"solution run {i}"] = r.log
            break
        outcomes = {t: r.tests.get(t, "missing") for t in new_ids}
        v.with_solution.append(outcomes)
        not_passing = [f"{t} ({o})" for t, o in outcomes.items() if o != "passed"]
        regressions = [t for t in p2p if r.tests.get(t) != "passed"]
        if not_passing:
            v.problems.append(f"Run {i}: new tests not passing with the solution: {not_passing[:20]}")
        if regressions:
            v.problems.append(f"Run {i}: the solution breaks {len(regressions)} existing tests, e.g. {regressions[:8]}")
        if not_passing or regressions:
            v.logs[f"solution run {i}"] = r.log
            break

    v.fail_to_pass = new_ids
    v.ok = not v.problems
    return v
