"""Grade one verifier run. Runs inside the task container with the system Python.

Reward rules (from the hackathon guide):
  * any pass_to_pass (existing regression) test not passing  -> 0.0
  * otherwise                                                 -> passing share of fail_to_pass tests
  * no results at all (pytest crashed before reporting)       -> 0.0

A test that is missing from the results (deleted, deselected, renamed) counts as not passing.
"""

from __future__ import annotations

import argparse
import json
import os
import sys


def grade(results: dict | None, fail_to_pass: list[str], pass_to_pass: list[str]) -> dict:
    tests = (results or {}).get("tests", {})
    p2p_failed = [t for t in pass_to_pass if tests.get(t) != "passed"]
    f2p_passed = [t for t in fail_to_pass if tests.get(t) == "passed"]
    f2p_failed = [t for t in fail_to_pass if tests.get(t) != "passed"]
    if results is None:
        reward, reason = 0.0, "no test results (pytest did not finish)"
    elif p2p_failed:
        reward, reason = 0.0, f"{len(p2p_failed)} regression test(s) not passing"
    elif not fail_to_pass:
        reward, reason = 0.0, "task has no fail_to_pass tests"
    else:
        reward = round(len(f2p_passed) / len(fail_to_pass), 4)
        reason = f"{len(f2p_passed)}/{len(fail_to_pass)} feature tests passing"
    return {
        "reward": reward,
        "reason": reason,
        "fail_to_pass": {"total": len(fail_to_pass), "passed": len(f2p_passed), "not_passing": f2p_failed},
        "pass_to_pass": {"total": len(pass_to_pass), "not_passing": p2p_failed[:200], "not_passing_count": len(p2p_failed)},
        "collect_errors": (results or {}).get("collect_errors", []),
        "outcomes": {t: tests.get(t, "missing") for t in fail_to_pass + p2p_failed[:200]},
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--results", required=True)
    ap.add_argument("--fail-to-pass", required=True)
    ap.add_argument("--pass-to-pass", required=True)
    ap.add_argument("--reward", required=True)
    ap.add_argument("--report", required=True)
    a = ap.parse_args()

    results = None
    if os.path.exists(a.results):
        with open(a.results, encoding="utf-8") as fh:
            results = json.load(fh)
    with open(a.fail_to_pass, encoding="utf-8") as fh:
        f2p = json.load(fh)
    with open(a.pass_to_pass, encoding="utf-8") as fh:
        p2p = json.load(fh)

    report = grade(results, f2p, p2p)
    with open(a.reward, "w", encoding="utf-8") as fh:
        fh.write(f"{report['reward']}\n")
    with open(a.report, "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=1)
    print(f"[verifier] reward={report['reward']} ({report['reason']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
