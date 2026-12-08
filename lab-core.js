// In-browser verifier: runs a task's whole test suite under Pyodide and grades it with the
// task's own harness (tf_report.py + grade.py), as tests/test.sh does inside Harbor's container.
// Shared by the page's Web Worker (lab-worker.js) and the build-time cross-check (site/check.mjs).

export const PYODIDE_VERSION = "0.27.7";
export const PYODIDE_URL = `https://cdn.jsdelivr.net/pyodide/v${PYODIDE_VERSION}/full/`;

// Lines are split the same way site/build.py splits them (keeping "\n").
function lines(text) {
  return text.match(/[^\n]*\n|[^\n]+$/g) || [];
}

function applyEdits(text, edits) {
  const out = lines(text);
  for (let i = edits.length - 1; i >= 0; i--) {
    const [start, end, repl] = edits[i];
    out.splice(start, end - start, ...repl);
  }
  return out.join("");
}

// The files to lay over the base commit for one trial.
//   nop:    hidden tests only (the code at the base commit)
//   oracle: hidden tests + reference solution
//   mutant: hidden tests + reference solution with one defect
export function overridesFor(taskPy, which, mutantId) {
  const files = { ...taskPy.tests };
  if (which === "nop") return files;
  Object.assign(files, taskPy.solution);
  if (which === "oracle") return files;
  const m = taskPy.mutants.find((x) => x.mutant_id === mutantId);
  if (!m || !m.edits) throw new Error(`mutant ${mutantId} cannot be rebuilt`);
  for (const [path, edits] of Object.entries(m.edits)) {
    const ref = taskPy.solution[path] ?? "";
    files[path] = applyEdits(ref, edits);
  }
  for (const path of m.delete || []) files[path] = null;
  return files;
}

export class Lab {
  constructor(py, onLog) {
    this.py = py;
    this.onLog = onLog || (() => {});
    this.runId = null;
    this.base = null;
    this.basePassing = null;
  }

  static async create(loadPyodide, runnerSource, onLog, options = {}) {
    const py = await loadPyodide({ indexURL: options.indexURL, stdout: () => {}, stderr: () => {} });
    const lab = new Lab(py, onLog);
    py.setStdout({ batched: (s) => lab.onLog(s) });
    py.setStderr({ batched: (s) => lab.onLog(s) });
    await py.loadPackage(["pytest", "micropip"], { messageCallback: () => {}, errorCallback: () => {} });
    py.FS.writeFile("/tf_runner.py", runnerSource);
    py.runPython("import sys; sys.path.insert(0, '/') if '/' not in sys.path else None; import tf_runner");
    lab.runner = py.pyimport("tf_runner");
    return lab;
  }

  // Load a repository at its base commit (base.json from site/build.py).
  async loadRun(runId, base) {
    if (this.runId === runId) return;
    if (this.runId) this.runner.reset();
    if (base.packages && base.packages.length) {
      const micropip = this.py.pyimport("micropip");
      await micropip.install(base.packages);
    }
    this.runner.setup(JSON.stringify(base));
    this.runId = runId;
    this.base = base;
    this.basePassing = null;
  }

  runSuite(overrides) {
    const raw = this.runner.run(JSON.stringify(overrides), this.base.test_dir);
    return JSON.parse(raw);
  }

  // Step 1: the suite at the base commit, to learn which regression tests can run in this
  // environment (no subprocesses, threads or terminal here).
  baseline() {
    const r = this.runSuite({});
    const tests = (r.results && r.results.tests) || {};
    this.basePassing = new Set(Object.keys(tests).filter((t) => tests[t] === "passed"));
    return { seconds: r.seconds, collected: Object.keys(tests).length, passing: this.basePassing.size };
  }

  // One graded trial, like a Harbor run of the nop or oracle agent (or a mutant of the oracle).
  trial(taskPy, which, mutantId) {
    if (!this.basePassing) this.baseline();
    const p2p = taskPy.pass_to_pass.filter((t) => this.basePassing.has(t));
    const r = this.runSuite(overridesFor(taskPy, which, mutantId));
    const graded = JSON.parse(
      this.runner.grade(JSON.stringify(r.results), JSON.stringify(taskPy.fail_to_pass), JSON.stringify(p2p)),
    );
    const tests = (r.results && r.results.tests) || {};
    const f2p = taskPy.fail_to_pass.map((t) => ({
      id: t,
      outcome: tests[t] || "missing",
      failure: r.failures ? r.failures[t] : undefined,
    }));
    const p2pFailed = graded.pass_to_pass.not_passing.map((t) => ({
      id: t,
      outcome: tests[t] || "missing",
      failure: r.failures ? r.failures[t] : undefined,
    }));
    return {
      which,
      mutantId,
      reward: graded.reward,
      reason: graded.reason,
      seconds: r.seconds,
      f2p,
      p2pChecked: p2p.length,
      p2pTotal: taskPy.pass_to_pass.length,
      p2pFailed: p2pFailed.slice(0, 50),
      p2pFailedCount: graded.pass_to_pass.not_passing_count,
      collectErrors: graded.collect_errors,
    };
  }
}
