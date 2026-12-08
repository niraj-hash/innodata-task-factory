// Re-run every graded trial of the published runs under Pyodide (the engine the web page uses)
// and compare each verdict with the one recorded in Docker/Harbor.
//
//   cd site && npm install && node check.mjs [run-id ...]
//
// Needs site/dist from `python site/build.py`. Writes site/browser-check/<run>.json; run
// site/build.py again afterwards so the page shows the result.

import { mkdir, readFile, writeFile } from "node:fs/promises";
import { loadPyodide } from "pyodide";
import { Lab, PYODIDE_VERSION } from "./static/lab-core.js";

const here = new URL(".", import.meta.url).pathname;
const data = `${here}dist/data/`;
const json = async (p) => JSON.parse(await readFile(p, "utf8"));

const index = await json(`${data}index.json`);
const wanted = process.argv.slice(2);
const runner = await readFile(`${here}static/runner.py`, "utf8");
const lab = await Lab.create(loadPyodide, runner, () => {});
await mkdir(`${here}browser-check`, { recursive: true });

for (const run of index.runs) {
  if (wanted.length && !wanted.includes(run.id)) continue;
  const started = Date.now();
  const base = await json(`${data}${run.id}/py/base.json`);
  const summary = await json(`${data}${run.id}/run.json`);
  await lab.loadRun(run.id, base);
  const b = lab.baseline();
  console.log(`[${run.id}] baseline: ${b.passing}/${b.collected} tests pass under Pyodide (${b.seconds}s)`);

  const out = { pyodide: PYODIDE_VERSION, date: new Date().toISOString(), baseline: b, tasks: {} };
  let trials = 0, agree = 0, skipped = 0;
  const disagreements = [];
  for (const t of summary.tasks) {
    const taskPy = await json(`${data}${run.id}/py/${t.name}.json`);
    const rec = { p2p_checked: 0, p2p_total: taskPy.pass_to_pass.length, matrix: {}, mutants: {} };
    for (const which of ["nop", "oracle"]) {
      const r = lab.trial(taskPy, which);
      const docker = t.harbor[which]?.reward;
      const ok = r.reward === docker;
      rec.p2p_checked = r.p2pChecked;
      rec.matrix[which] = { reward: r.reward, reason: r.reason, seconds: r.seconds, docker, agree: ok,
                            p2p_failed: r.p2pFailed.map((x) => x.id) };
      trials++; if (ok) agree++; else disagreements.push(`${t.name} ${which}: browser ${r.reward} (${r.reason}: ${r.p2pFailed.map((x) => x.id).join(", ")}) vs docker ${docker}`);
      console.log(`[${run.id}] ${t.name} ${which}: ${r.reward} (${r.reason}) docker ${docker} ${ok ? "OK" : "DIFFERENT"}`);
    }
    for (const m of taskPy.mutants) {
      if (m.equivalent || m.killed === null || m.killed === undefined || !m.edits) {
        rec.mutants[m.mutant_id] = { skipped: m.equivalent ? "equivalent" : !m.edits ? "not rebuilt" : "not counted" };
        skipped++;
        continue;
      }
      const r = lab.trial(taskPy, "mutant", m.mutant_id);
      const killed = r.reward < 1.0;
      const ok = killed === m.killed;
      rec.mutants[m.mutant_id] = { reward: r.reward, reason: r.reason, killed, docker_killed: m.killed,
                                   docker_note: m.note, agree: ok, p2p_failed: r.p2pFailed.map((x) => x.id) };
      trials++; if (ok) agree++; else disagreements.push(`${t.name} ${m.mutant_id}: browser ${r.reason} (${r.p2pFailed.map((x) => x.id).join(", ")}) vs docker ${m.note}`);
      console.log(`[${run.id}] ${t.name} ${m.mutant_id}: ${killed ? "killed" : "survived"} (${r.reason}) docker ${m.killed ? "killed" : "survived"} ${ok ? "OK" : "DIFFERENT"}`);
    }
    out.tasks[t.name] = rec;
  }
  out.summary = { trials, agree, skipped, disagreements, seconds: Math.round((Date.now() - started) / 1000),
                  baseline_passing: b.passing, baseline_collected: b.collected };
  await writeFile(`${here}browser-check/${run.id}.json`, JSON.stringify(out, null, 1));
  console.log(`[${run.id}] ${agree}/${trials} verdicts agree with Docker (${skipped} skipped)`);
}
