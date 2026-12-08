// Web Worker that hosts Pyodide, so the page stays responsive while a test suite runs.
import { loadPyodide } from "https://cdn.jsdelivr.net/pyodide/v0.27.7/full/pyodide.mjs";
import { Lab, PYODIDE_URL } from "./lab-core.js";

let lab = null;
const cache = new Map();

async function getJSON(url) {
  if (!cache.has(url)) {
    const r = await fetch(url);
    if (!r.ok) throw new Error(`${url}: HTTP ${r.status}`);
    cache.set(url, await r.json());
  }
  return cache.get(url);
}

const log = (s) => self.postMessage({ log: s });

self.onmessage = async (e) => {
  const { id, cmd, args = {} } = e.data;
  try {
    let result;
    if (cmd === "init") {
      if (!lab) {
        const src = await (await fetch("runner.py")).text();
        lab = await Lab.create(loadPyodide, src, log, { indexURL: PYODIDE_URL });
      }
      result = { python: lab.py.runPython("import sys; sys.version.split()[0]") };
    } else if (cmd === "loadRun") {
      const base = await getJSON(`data/${args.run}/py/base.json`);
      await lab.loadRun(args.run, base);
      result = { files: Object.keys(base.files).length };
    } else if (cmd === "baseline") {
      result = lab.baseline();
    } else if (cmd === "trial") {
      const task = await getJSON(`data/${args.run}/py/${args.task}.json`);
      result = lab.trial(task, args.which, args.mutant);
    } else {
      throw new Error(`unknown command ${cmd}`);
    }
    self.postMessage({ id, ok: true, result });
  } catch (err) {
    self.postMessage({ id, ok: false, error: String((err && err.message) || err) });
  }
};
