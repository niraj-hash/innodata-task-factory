"""pytest plugin: write every test's final outcome to the JSON file named by $TF_REPORT.

Loaded with ``-p tf_report`` (the harness directory is put on PYTHONPATH). It is the
single source of truth for grading, both inside Harbor's verifier and in the
pipeline's own sandbox runs, so the two can never disagree about a test's outcome.
"""

from __future__ import annotations

import json
import os

_phases: dict[str, dict[str, str]] = {}
_collect_errors: list[str] = []


def _phase_outcome(report) -> str:
    if hasattr(report, "wasxfail"):
        return "xfailed" if report.skipped else "xpassed"
    return report.outcome  # "passed" | "failed" | "skipped"


def pytest_runtest_logreport(report) -> None:
    _phases.setdefault(report.nodeid, {})[report.when] = _phase_outcome(report)


def pytest_collectreport(report) -> None:
    if report.failed:
        _collect_errors.append(report.nodeid or "<session>")


def _final(phases: dict[str, str]) -> str:
    values = set(phases.values())
    if "failed" in values:
        return "failed"
    if phases.get("setup") == "skipped" or phases.get("call") == "skipped":
        return "skipped"
    if "xfailed" in values:
        return "xfailed"
    if phases.get("call") == "xpassed":
        return "xpassed"
    if phases.get("call") == "passed":
        return "passed"
    return "error"


def pytest_sessionfinish(session, exitstatus) -> None:
    path = os.environ.get("TF_REPORT")
    if not path:
        return
    data = {
        "exitstatus": int(exitstatus),
        "collect_errors": _collect_errors,
        "tests": {nodeid: _final(p) for nodeid, p in sorted(_phases.items())},
    }
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=1)
