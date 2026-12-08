"""Run a repository's test suite inside Pyodide and grade it the way the Harbor verifier does.

The task's tests/test.sh runs, in Docker:
    PYTHONPATH=/tests/harness TF_REPORT=... python -m pytest -p tf_report -p no:cacheprovider \
        --continue-on-collection-errors -q tests
and grades with tests/harness/grade.py. This module does the same in the browser, with the same
tf_report.py plugin and the same grade.py, on files written into Pyodide's in-memory file system.
"""

import gc
import importlib
import json
import logging
import os
import sys
import time

ROOT = "/work"
HARNESS = "/harness"
REPORT = "/tmp/tf_results.json"
_FRESH = None  # interpreter state right after setup(), restored before every run


def _write(path, content):
    full = os.path.join(ROOT, path)
    if content is None:
        if os.path.exists(full):
            os.remove(full)
        return
    os.makedirs(os.path.dirname(full), exist_ok=True)
    with open(full, "w", encoding="utf-8") as fh:
        fh.write(content)


def _read(path):
    full = os.path.join(ROOT, path)
    if not os.path.exists(full):
        return None
    with open(full, encoding="utf-8") as fh:
        return fh.read()


def setup(base_json):
    """Write the repository at its base commit and the verifier harness."""
    base = json.loads(base_json)
    for path, content in base["files"].items():
        _write(path, content)
    os.makedirs(HARNESS, exist_ok=True)
    for name, content in base["harness"].items():
        with open(os.path.join(HARNESS, name), "w", encoding="utf-8") as fh:
            fh.write(content)
    for p in (HARNESS, os.path.join(ROOT, base["src_root"])):
        if p not in sys.path:
            sys.path.insert(0, p)
    sys.dont_write_bytecode = True
    os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
    os.environ["TF_REPORT"] = REPORT
    os.chdir(ROOT)
    global _FRESH
    root = logging.getLogger()
    _FRESH = {"environ": dict(os.environ), "root_level": root.level, "root_handlers": list(root.handlers),
              "loggers": set(logging.Logger.manager.loggerDict), "disable": logging.root.manager.disable}
    return len(base["files"])


def _fresh_process():
    """Make the interpreter look like a new process, as each Harbor trial is in Docker.

    Tests that skip their own clean-up (a mutant can break a clean-up callback) would otherwise leave
    global state behind (a logger's level, an environment variable) for the next run to trip over.
    """
    if _FRESH is None:
        return
    os.environ.clear()
    os.environ.update(_FRESH["environ"])
    os.chdir(ROOT)
    root = logging.getLogger()
    root.setLevel(_FRESH["root_level"])
    root.handlers[:] = _FRESH["root_handlers"]
    logging.disable(_FRESH["disable"])
    manager = logging.Logger.manager
    for name in list(manager.loggerDict):
        if name not in _FRESH["loggers"]:
            del manager.loggerDict[name]
    manager._clear_cache()


class _Failures:
    """Keeps a short traceback for every failing test, for display (grading uses tf_report only)."""

    def __init__(self):
        self.text = {}

    def pytest_runtest_logreport(self, report):
        if report.failed and report.nodeid not in self.text:
            try:
                self.text[report.nodeid] = report.longreprtext[-2000:]
            except Exception:  # noqa: BLE001
                self.text[report.nodeid] = "(no traceback)"


def reset():
    """Remove the current repository so another one can be loaded."""
    import shutil

    _purge()
    _fresh_process()
    shutil.rmtree(ROOT, ignore_errors=True)
    sys.path[:] = [p for p in sys.path if not p.startswith(ROOT)]


def _purge():
    """Forget every module loaded from the work tree or the harness, so the next run imports fresh code."""
    for name, mod in list(sys.modules.items()):
        f = getattr(mod, "__file__", None) or ""
        if f.startswith(ROOT + "/") or f.startswith(HARNESS + "/"):
            del sys.modules[name]
    importlib.invalidate_caches()
    # In Docker every trial is a fresh process. Here the interpreter is reused, so collect the previous
    # run's garbage now: otherwise its ResourceWarnings surface inside a random test of the next run
    # (Click's pytest config turns warnings into errors).
    gc.collect()


def run(overrides_json, test_dir="tests"):
    """Apply {path: content|null} on top of the base files, run the suite, grade, restore.

    Returns the tf_report results ({"tests": {nodeid: outcome}, ...}) plus timing.
    """
    import pytest

    overrides = json.loads(overrides_json)
    saved = {p: _read(p) for p in overrides}
    for p, c in overrides.items():
        _write(p, c)
    if os.path.exists(REPORT):
        os.remove(REPORT)
    _purge()
    _fresh_process()
    failures = _Failures()
    t0 = time.time()
    try:
        code = pytest.main(["-p", "tf_report", "-p", "no:cacheprovider", "--continue-on-collection-errors",
                            "-q", "-rN", "--tb=no", "--color=no", test_dir], plugins=[failures])
    finally:
        for p, c in saved.items():
            _write(p, c)
        _purge()
        _fresh_process()
    results = None
    if os.path.exists(REPORT):
        with open(REPORT, encoding="utf-8") as fh:
            results = json.load(fh)
    return json.dumps({"exit": int(code), "seconds": round(time.time() - t0, 2), "results": results,
                       "failures": failures.text})


def grade(results_json, f2p_json, p2p_json):
    """The verifier's own grade() from tests/harness/grade.py."""
    _purge()
    grade_mod = importlib.import_module("grade")
    out = grade_mod.grade(json.loads(results_json), json.loads(f2p_json), json.loads(p2p_json))
    return json.dumps(out)
