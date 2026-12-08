// Coding Task Factory explorer: every number and file shown here is read from data/, which
// site/build.py writes from the factory's run folders.
import { PYODIDE_VERSION } from "./lab-core.js";

const app = document.getElementById("app");
const nav = document.getElementById("nav");
const runSelect = document.getElementById("run");
const cache = new Map();
let index = null;

// ------------------------------------------------------------------ helpers
async function getJSON(url) {
  if (!cache.has(url)) {
    cache.set(url, fetch(url).then((r) => {
      if (!r.ok) throw new Error(`${url}: HTTP ${r.status}`);
      return r.json();
    }));
  }
  return cache.get(url);
}
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmt = (n, d = 0) => (n === null || n === undefined || Number.isNaN(n) ? "–" : Number(n).toLocaleString("en-US", { maximumFractionDigits: d, minimumFractionDigits: d }));
const md = (s) => (window.DOMPurify && window.marked ? DOMPurify.sanitize(marked.parse(s || "")) : `<pre>${esc(s)}</pre>`);
const mdInline = (s) => (window.DOMPurify && window.marked ? DOMPurify.sanitize(marked.parseInline(s || "")) : esc(s));
const short = (sha) => (sha || "").slice(0, 7);
const sum = (xs) => xs.reduce((a, b) => a + (b || 0), 0);
const plural = (n, w, ws) => `${fmt(n)} ${n === 1 ? w : ws || w + "s"}`;

function langOf(path) {
  if (/Dockerfile$/.test(path)) return "dockerfile";
  const ext = (path.split(".").pop() || "").toLowerCase();
  return { py: "python", sh: "bash", patch: "diff", diff: "diff", json: "json", toml: "ini", md: "markdown", log: "plaintext" }[ext] || "plaintext";
}
function code(text, lang = "plaintext", cls = "") {
  return `<pre class="code ${cls}"><code class="language-${lang}">${esc(text)}</code></pre>`;
}
function highlight(root = app) {
  if (!window.hljs) return;
  root.querySelectorAll("pre code").forEach((el) => {
    if (el.dataset.hl || el.textContent.length > 250000) return;
    el.dataset.hl = "1";
    try { hljs.highlightElement(el); } catch { /* plain text is fine */ }
  });
}
function rewardBadge(r, expected) {
  if (r === null || r === undefined) return `<span class="badge">–</span>`;
  const cls = expected === undefined || expected === null ? "" : r === expected ? "ok" : "bad";
  return `<span class="badge ${cls}">${Number(r).toFixed(r === 0 || r === 1 ? 1 : 2)}</span>`;
}
function minutes(run) {
  if (!run.started_at || !run.finished_at) return null;
  return Math.round((new Date(run.finished_at) - new Date(run.started_at)) / 60000);
}
function href(...parts) { return "#/" + parts.map(encodeURIComponent).join("/"); }

// ------------------------------------------------------------------ routing
function parseRoute() {
  const parts = location.hash.replace(/^#\/?/, "").split("?")[0].split("/").filter(Boolean).map(decodeURIComponent);
  const runIds = index.runs.map((r) => r.id);
  let run = runIds[0];
  if (parts[0] === "howto") return { page: "howto", run: sessionStorage_get("run") || run };
  if (runIds.includes(parts[0])) run = parts.shift();
  const page = parts[0] || "overview";
  return { page, run, task: parts[1], tab: parts[2] };
}
function sessionStorage_get(k) { try { return sessionStorage.getItem(k); } catch { return null; } }
function sessionStorage_set(k, v) { try { sessionStorage.setItem(k, v); } catch { /* private mode */ } }

const PAGES = [
  ["overview", "Overview"],
  ["tasks", "Tasks"],
  ["verify", "Verify live"],
  ["ideas", "Ideation"],
  ["report", "Run report"],
  ["howto", "Run it yourself"],
];

function renderNav(route) {
  nav.innerHTML = PAGES.map(([id, label]) => {
    const target = id === "howto" ? "#/howto" : id === "overview" ? href(route.run) : href(route.run, id);
    const on = route.page === id || (id === "tasks" && route.page === "task");
    return `<a href="${target}" class="${on ? "on" : ""}">${label}</a>`;
  }).join("");
  runSelect.value = route.run;
}

async function route() {
  const r = parseRoute();
  if (r.page === "tasks" && r.task) { r.page = "task"; }
  sessionStorage_set("run", r.run);
  renderNav(r);
  const run = await getJSON(`data/${r.run}/run.json`);
  const view = { overview, tasks: taskList, task: taskPage, verify: verifyPage, ideas: ideasPage, report: reportPage, howto: howtoPage }[r.page] || overview;
  try {
    await view(run, r);
  } catch (err) {
    console.error(err);
    app.innerHTML = `<div class="callout warn">Could not show this page: ${esc(err.message)}</div>`;
  }
  highlight();
  if (!r.keepScroll) window.scrollTo({ top: 0 });
  const pageName = r.page === "task" ? r.task : r.page === "overview" ? "Coding Task Factory" : PAGES.find((p) => p[0] === r.page)?.[1];
  document.title = `${pageName || "Coding Task Factory"} · ${run.label}`;
}

// ------------------------------------------------------------------ overview
const STAGES = [
  ["Snapshot", "Build the task image at the release commit; run the suite twice to find stable tests.", (r) => `${fmt(r.baseline?.pass_to_pass)} stable tests`],
  ["Profile", "The library's users, test helpers and the categories tasks must vary across.", (r) => `${plural((r.profile?.categories || []).length, "category", "categories")}, ${r.profile?.source === "config" ? "from the config" : "derived by Claude"}`],
  ["Ideate", "Claude reads the code and proposes feature ideas across the categories.", (r) => plural(r.ideas.length, "idea")],
  ["Screen", "Drop bug fixes, features that exist here or upstream, large or unrealistic ideas.", (r) => `${fmt(r.rejected.length)} rejected`],
  ["Select", "One idea per category with low overlap; a separate judge call checks variation.", (r) => `${fmt(r.tasks.length)} selected`],
  ["Implement", "A Claude agent edits a worktree and writes tests, running them in a container sandbox.", (r) => `${fmt(sum(r.tasks.map((t) => t.agent_turns)))} agent turns`],
  ["Verify", "Clean container: new tests fail without the solution, pass with it 3×, no regressions. Failures go back to the agent.", (r) => `${fmt(sum(r.tasks.map((t) => (t.repair_rounds || 1) - 1)))} automatic repairs`, true],
  ["Instruct", "Claude writes instruction.md; a reviewer checks every tested behaviour is specified.", (r) => `${fmt(r.tasks.length)} reviewed`],
  ["Package", "Harbor task folder: instruction, pinned environment, solution, hidden tests, grader.", () => "Harbor 0.25 format"],
  ["Validate", "harbor run with the nop agent (expect 0.0) and the oracle agent (expect 1.0).", (r) => `${fmt(r.tasks.reduce((n, t) => n + Object.values(t.harbor).filter((h) => h.ok).length, 0))}/${fmt(r.harbor_checks)} as expected`],
  ["Mutate", "Broken variants of each solution; the hidden tests must notice them.", (r) => `${fmt(r.killed)}/${fmt(r.mutants)} caught`],
  ["Report", "REPORT.md and metrics.json with timings, model usage and cost.", (r) => `${minutes(r) ?? "–"} min · $${fmt(r.cost_usd, 2)}`],
];

async function overview(run) {
  const tasks = run.tasks;
  const okChecks = tasks.reduce((n, t) => n + Object.values(t.harbor).filter((h) => h.ok).length, 0);
  const f2p = sum(tasks.map((t) => t.fail_to_pass));
  const bc = run.browser_check?.summary;
  app.innerHTML = `
  <section class="hero">
    <div class="eyebrow">Innodata AI Hackathon 2026 · Track 1 · Team Runvance</div>
    <h1>Coding Task Factory</h1>
    <p class="lede">A reusable pipeline that reads a repository at a real release commit and produces
      feature-development tasks in the <b>Harbor</b> format, each proven valid by Harbor's nop/oracle matrix
      and by mutation testing. Point it at another repository with a config file.</p>
    <div class="callout accent small"><b>${esc(run.kind)}:</b> ${esc(run.label)} at commit
      <a href="${esc(run.repo_url)}/commit/${esc(run.base.commit)}" class="mono">${short(run.base.commit)}</a>
      (${esc(run.base.subject)}), model <span class="mono">${esc(run.model)}</span>. ${esc(run.note)}</div>
    <div class="cta">
      <a class="btn btn-primary" href="${href(run.id, "verify")}">Re-run the validation in your browser</a>
      <a class="btn" href="${href(run.id, "tasks")}">Browse the ${tasks.length} tasks</a>
      <a class="btn" href="${esc(index.repo_url)}">Source code</a>
    </div>
  </section>

  <div class="kpis">
    <div class="kpi"><div class="v">${tasks.length}</div><div class="l">Harbor tasks, one per behaviour category</div></div>
    <div class="kpi"><div class="v">${okChecks}/${run.harbor_checks}</div><div class="l">Harbor trials as expected (nop 0.0, oracle 1.0)</div></div>
    <div class="kpi"><div class="v">${run.killed}/${run.mutants}</div><div class="l">broken solutions caught by the hidden tests</div></div>
    <div class="kpi"><div class="v">${fmt(f2p)}</div><div class="l">hidden feature tests (fail before, pass after)</div></div>
    <div class="kpi"><div class="v">${fmt(run.baseline?.pass_to_pass)}</div><div class="l">regression tests every solution keeps passing</div></div>
    <div class="kpi"><div class="v">${minutes(run) ?? "–"} min</div><div class="l">end to end, about $${fmt(run.cost_usd, 2)} of model use</div></div>
  </div>
  ${bc ? `<p class="small muted">Re-checked under Pyodide before publishing: <b>${bc.agree}/${bc.trials}</b> trial verdicts match the recorded Docker results.
    <a href="${href(run.id, "verify")}">Run them yourself →</a></p>` : ""}

  <h2>The pipeline</h2>
  <p class="muted">Each stage caches its output in the run folder, so a run resumes where it stopped. Figures are from this run.</p>
  <div class="pipeline">${STAGES.map(([n, d, f, loop]) => `
    <div class="stage ${loop ? "loop" : ""}"><div class="n">${n}</div><div class="d">${d}</div><div class="f">${esc(f(run))}</div></div>`).join("")}
  </div>

  <h2>Tasks produced</h2>
  ${taskTable(run)}

  <h2>Why each task can be trusted</h2>
  <div class="grid three">
    <div class="card"><h3 style="margin-top:0">Measured, not declared</h3><p class="small muted">fail_to_pass is every new test that fails at the base commit and passes with the solution in a clean container, three runs in a row. pass_to_pass is every existing test that passes in two clean baseline runs.</p></div>
    <div class="card"><h3 style="margin-top:0">Harbor's own matrix</h3><p class="small muted">Each package runs through <span class="mono">harbor run</span> with the nop agent (must score 0.0) and the oracle agent (must score 1.0), using the same test.sh and grade.py an evaluated agent faces.</p></div>
    <div class="card"><h3 style="margin-top:0">Tests that bite</h3><p class="small muted">Mutation testing drops hunks, flips operators and deletes statements in the reference solution; each mutant is graded like a trial and must score below 1.0.</p></div>
    <div class="card"><h3 style="margin-top:0">New features only</h3><p class="small muted">Every hidden test is also run against upstream <span class="mono">main</span>: none pass there, so no task asks for something the maintainers already built.</p></div>
    <div class="card"><h3 style="margin-top:0">Fair instructions</h3><p class="small muted">A reviewer call checks that every assertion in the hidden tests is specified in instruction.md, that it does not leak the solution, and that it is not a bug fix.</p></div>
    <div class="card"><h3 style="margin-top:0">No manual fixes</h3><p class="small muted">Every file in the task folders was written by the pipeline. Verification failures go back to the same agent session (up to three repair rounds).</p></div>
  </div>`;
}

function taskTable(run) {
  return `<div class="table-wrap"><table>
    <thead><tr><th>Task</th><th>Category</th><th class="num">Feature tests</th><th class="c">nop</th><th class="c">oracle</th><th class="num">Mutants caught</th></tr></thead>
    <tbody>${run.tasks.map((t) => `
      <tr class="click" data-go="${href(run.id, "tasks", t.name)}">
        <td><a href="${href(run.id, "tasks", t.name)}" class="mono">${esc(t.name)}</a><div class="small muted">${mdInline(t.title)}</div></td>
        <td><span class="chip cat">${esc(t.category)}</span></td>
        <td class="num">${fmt(t.fail_to_pass)}</td>
        <td class="c">${rewardBadge(t.harbor.nop?.reward, 0)}</td>
        <td class="c">${rewardBadge(t.harbor.oracle?.reward, 1)}</td>
        <td class="num">${fmt(t.mutation.killed)}/${fmt(t.mutation.mutants)}</td>
      </tr>`).join("")}
    </tbody></table></div>`;
}

// ------------------------------------------------------------------ tasks
async function taskList(run) {
  app.innerHTML = `
  <div class="crumbs">${esc(run.label)}</div>
  <h1>Tasks</h1>
  <p class="muted">${run.tasks.length} Harbor tasks, one per behaviour category. Open a task to read what the evaluated agent sees, the hidden tests, the reference solution and the evidence.</p>
  <div class="grid two">${run.tasks.map((t) => `
    <a class="card" href="${href(run.id, "tasks", t.name)}" style="display:grid;gap:8px;color:inherit;text-decoration:none">
      <div style="display:flex;justify-content:space-between;gap:8px;align-items:center;flex-wrap:wrap">
        <span class="chip cat">${esc(t.category)}</span>
        <span class="small">nop ${rewardBadge(t.harbor.nop?.reward, 0)} oracle ${rewardBadge(t.harbor.oracle?.reward, 1)}</span>
      </div>
      <div style="font-weight:650">${mdInline(t.title)}</div>
      <div class="small muted">${mdInline(t.user_story)}</div>
      <div class="small faint mono">${esc(t.name)}</div>
      <div style="display:flex;gap:6px;flex-wrap:wrap">
        <span class="chip">${plural(t.fail_to_pass, "feature test")}</span>
        <span class="chip">${plural(t.solution_lines, "solution line")}</span>
        <span class="chip">${t.mutation.killed}/${t.mutation.mutants} mutants caught</span>
        <span class="chip">${(t.repair_rounds || 1) - 1 ? plural((t.repair_rounds || 1) - 1, "repair round") : "passed first verification"}</span>
      </div>
    </a>`).join("")}
  </div>`;
}

const TABS = [
  ["instruction", "Instruction"],
  ["tests", "Hidden tests"],
  ["solution", "Reference solution"],
  ["package", "Package files"],
  ["validation", "Harbor validation"],
  ["mutation", "Mutation testing"],
  ["making", "How it was made"],
];

async function taskPage(run, r) {
  const summary = run.tasks.find((t) => t.name === r.task);
  if (!summary) { app.innerHTML = `<p>No task named ${esc(r.task)} in this run. <a href="${href(run.id, "tasks")}">All tasks</a></p>`; return; }
  const task = await getJSON(`data/${run.id}/tasks/${r.task}.json`);
  const tab = TABS.some(([id]) => id === r.tab) ? r.tab : "instruction";
  const body = { instruction: tabInstruction, tests: tabTests, solution: tabSolution, package: tabPackage, validation: tabValidation, mutation: tabMutation, making: tabMaking }[tab](task, run, summary);
  app.innerHTML = `
  <div class="crumbs"><a href="${href(run.id)}">${esc(run.label)}</a> / <a href="${href(run.id, "tasks")}">Tasks</a> / <span class="mono">${esc(task.name)}</span></div>
  <div class="taskhead">
    <h1>${mdInline(task.title)}</h1>
    <div class="meta">
      <span class="chip cat">${esc(task.category)}</span>
      <span class="chip">${plural(summary.fail_to_pass, "feature test")}</span>
      <span class="chip">${fmt(summary.pass_to_pass)} regression tests</span>
      <span class="chip">${plural(summary.solution_lines, "line")} in ${(summary.solution_files || []).map(esc).join(", ")}</span>
      <span class="chip ${summary.harbor.nop?.ok ? "ok" : "bad"}">nop ${fmt(summary.harbor.nop?.reward, 1)}</span>
      <span class="chip ${summary.harbor.oracle?.ok ? "ok" : "bad"}">oracle ${fmt(summary.harbor.oracle?.reward, 1)}</span>
      <span class="chip">${summary.mutation.killed}/${summary.mutation.mutants} mutants caught</span>
    </div>
  </div>
  <nav class="tabs">${TABS.map(([id, label]) => `<a href="${href(run.id, "tasks", task.name, id)}" class="${id === tab ? "on" : ""}">${label}</a>`).join("")}</nav>
  <div id="tab">${body}</div>`;
  bindTab(task, run);
}

function tabInstruction(task) {
  return `<p class="small muted">instruction.md is the only file the evaluated agent sees (${fmt(task.metrics.instruction_words)} words). It was written by Claude and checked by a separate reviewer call (see <i>How it was made</i>).</p>
  <div class="card md">${md(task.files["instruction.md"])}</div>`;
}

function tabTests(task) {
  const tests = Object.entries(task.files).filter(([p]) => p.startsWith("tests/feature_tests/") && p.endsWith(".py"));
  const f2p = JSON.parse(task.files["tests/fail_to_pass.json"] || "[]");
  return `<p class="small muted">Hidden from the agent. Harbor's verifier restores <span class="mono">tests/</span> to the base commit,
    applies <span class="mono">tests/test.patch</span> (this file) and runs the whole suite: the ${fmt(f2p.length)} tests below must pass,
    and so must all ${fmt(task.pass_to_pass_count)} existing regression tests.</p>
  ${tests.map(([p, t]) => `<div class="filehead"><span>${esc(p.replace("tests/feature_tests/", "tests/"))}</span><span>${plural((t.match(/\n/g) || []).length, "line")}</span></div>${code(t, "python")}`).join("")}
  <h3>fail_to_pass.json (${f2p.length})</h3>
  <div class="testgrid">${f2p.map((t) => `<div class="t skipped">${esc(t.split("::").slice(1).join("::"))}</div>`).join("")}</div>`;
}

function tabSolution(task) {
  const p = task.files["solution/solution.patch"] || "";
  return `<p class="small muted">The reference implementation written by the agent. <span class="mono">solution/solve.sh</span> applies it at the base commit; this is what the oracle agent runs.</p>
  <div class="filehead"><span>solution/solution.patch</span><span>${(task.metrics.solution_files || []).map(esc).join(", ")}</span></div>
  ${code(p, "diff")}`;
}

function tabPackage(task) {
  const files = Object.keys(task.files);
  const first = files.includes("task.toml") ? "task.toml" : files[0];
  return `<p class="small muted">The Harbor task folder as packaged: <span class="mono">instruction.md</span>, <span class="mono">task.toml</span>,
    <span class="mono">environment/</span>, <span class="mono">solution/</span> and <span class="mono">tests/</span>.
    <span class="mono">tests/pass_to_pass.json</span> (${fmt(task.pass_to_pass_count)} test ids) is left out of this view for size.</p>
  <div class="files">
    <div class="filelist">${files.map((f) => `<a href="javascript:void 0" data-file="${esc(f)}" class="${f === first ? "on" : ""}">${esc(f)}</a>`).join("")}</div>
    <div id="fileview">${fileView(task, first)}</div>
  </div>`;
}
function fileView(task, path) {
  const t = task.files[path] || "";
  return `<div class="filehead" style="margin-top:0"><span>${esc(path)}</span><span>${plural((t.match(/\n/g) || []).length, "line")}</span></div>${code(t, langOf(path))}`;
}

function tabValidation(task, run) {
  const h = task.harbor;
  const card = (agent, expect, what) => {
    const x = h[agent];
    if (!x) return "";
    return `<div class="card">
      <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap">
        <h3 style="margin:0">${agent} agent</h3>
        <span>${rewardBadge(x.reward, expect)} <span class="small muted">expected ${expect.toFixed(1)}</span></span>
      </div>
      <p class="small muted" style="margin-top:6px">${what}</p>
      <dl class="kv">
        <dt>Result</dt><dd>${esc(x.grading_reason)}</dd>
        <dt>Duration</dt><dd>${fmt(x.seconds, 1)} s</dd>
        ${x.trial?.trial_name ? `<dt>Trial</dt><dd class="mono">${esc(x.trial.trial_name)}</dd>` : ""}
        ${x.grading?.pass_to_pass ? `<dt>Regression tests</dt><dd>${fmt(x.grading.pass_to_pass.total - x.grading.pass_to_pass.not_passing_count)} of ${fmt(x.grading.pass_to_pass.total)} passing</dd>` : ""}
      </dl>
      ${x.command ? `<div class="filehead">command</div>${code(x.command, "bash", "short")}` : ""}
      ${x.test_stdout ? `<div class="filehead">verifier output (tests/test.sh)</div>${code(x.test_stdout, "plaintext", "short log")}` : ""}
    </div>`;
  };
  return `<p class="small muted">Recorded by <span class="mono">factory validate</span>, which runs Harbor 0.25 on the packaged folder in Docker.
    <a href="${href(run.id, "verify")}">Re-run both trials in your browser →</a></p>
    <div class="grid two">${card("nop", 0, "Does nothing: the code stays at the base commit, so the hidden tests must fail.")}${card("oracle", 1, "Runs solution/solve.sh: with the reference solution every hidden and regression test must pass.")}</div>`;
}

function tabMutation(task, run) {
  const m = task.mutation || {};
  const check = run.browser_check?.tasks?.[task.name]?.mutants || {};
  const kinds = { hunk_drop: "Hunk drop", operator: "Operator flip", deletion: "Statement deletion" };
  return `<p class="small muted">Each mutant is the reference solution with one deliberate defect, graded exactly like a Harbor trial in Docker.
    A mutant is caught when its reward is below 1.0. Hunk drops that only change docstrings, comments or annotations cannot change behaviour and are not counted.</p>
  <div class="kpis">
    <div class="kpi"><div class="v">${m.killed}/${m.mutants}</div><div class="l">mutants caught (score ${fmt(m.score, 3)})</div></div>
    ${Object.entries(m.by_kind || {}).map(([k, v]) => `<div class="kpi"><div class="v">${v.killed}/${v.mutants}</div><div class="l">${kinds[k] || k}</div></div>`).join("")}
  </div>
  ${(m.survivors || []).length ? `<div class="callout warn small" style="margin:10px 0"><b>Survivors:</b> ${(m.survivors || []).map(esc).join("; ")}.
     Each deletes a final <span class="mono">return None</span> / <span class="mono">return False</span> whose caller only tests truthiness, so the behaviour cannot change.</div>` : ""}
  <div class="toolbar"><h2>All mutants</h2><div class="acts"><a class="btn" href="${href(run.id, "verify")}?task=${encodeURIComponent(task.name)}">Run them in your browser →</a></div></div>
  <div class="table-wrap"><table>
    <thead><tr><th>Mutant</th><th>Kind</th><th>Change</th><th>Docker</th>${Object.keys(check).length ? "<th>Pyodide re-check</th>" : ""}</tr></thead>
    <tbody>${(m.details || []).map((d) => {
      const c = check[d.mutant_id];
      const docker = d.equivalent ? `<span class="chip">equivalent</span>` : d.killed === true ? `<span class="chip ok">caught</span>` : d.killed === false ? `<span class="chip warn">survived</span>` : `<span class="chip">not counted</span>`;
      const pc = !c ? "" : c.skipped ? `<span class="chip">${esc(c.skipped)}</span>` : `<span class="chip ${c.killed ? "ok" : "warn"}">${c.killed ? "caught" : "survived"}</span> <span class="agree ${c.agree ? "yes" : "no"}">${c.agree ? "same" : "differs"}</span>`;
      return `<tr><td class="mono small nowrap">${esc(d.mutant_id)}</td><td class="small nowrap">${kinds[d.kind] || esc(d.kind)}</td>
        <td class="small">${esc(d.description)}<div class="faint">${esc(d.note)}</div></td><td>${docker}</td>${Object.keys(check).length ? `<td class="nowrap">${pc}</td>` : ""}</tr>`;
    }).join("")}</tbody></table></div>`;
}

function toolSummary(d) {
  const i = d.input || {};
  if (d.name === "str_replace_based_edit_tool") return `${i.command || ""} ${(i.path || "").replace(/^\/repo\//, "")}${i.view_range ? ` [${i.view_range.join("–")}]` : ""}`;
  if (d.name === "search_code") return `/${i.pattern || ""}/ in ${i.path || "."}`;
  if (d.name === "run_tests") return `pytest ${(i.args || []).join(" ")}`;
  return JSON.stringify(i).slice(0, 140);
}

function transcriptView(tr) {
  if (!tr.length) return `<p class="muted small">No transcript recorded.</p>`;
  return `<div class="timeline">${tr.map((r, n) => {
    const d = r.data;
    if (r.kind === "assistant") {
      return `<details class="ev assistant" open><summary><span class="who">agent</span><span class="what">${esc(String(d).split("\n")[0].slice(0, 160))}</span></summary><div class="inner md small">${md(String(d))}</div></details>`;
    }
    if (r.kind === "user") {
      return `<details class="ev user"><summary><span class="who">${n === 0 ? "brief" : "factory"}</span><span class="what">${esc(String(d).split("\n")[0].slice(0, 160))}</span></summary><div class="inner">${code(String(d), "plaintext", "short log")}</div></details>`;
    }
    if (r.kind === "tool" && d && typeof d === "object") {
      const inp = d.input || {};
      const big = inp.new_str || inp.file_text || inp.insert_text;
      return `<details class="ev tool"><summary><span class="who">${esc(d.name === "str_replace_based_edit_tool" ? "editor" : d.name)}</span><span class="what mono">${esc(toolSummary(d))}${d.is_error ? " · error" : ""}</span></summary>
        <div class="inner">${big ? code(big, "python", "short") : ""}${inp.old_str ? `<div class="filehead">replaces</div>${code(inp.old_str, "python", "short")}` : ""}
        ${d.output ? `<div class="filehead">output</div>${code(d.output, "plaintext", "short log")}` : ""}</div></details>`;
    }
    return `<details class="ev"><summary><span class="who">${esc(r.kind)}</span><span class="what">${esc(JSON.stringify(d).slice(0, 140))}</span></summary></details>`;
  }).join("")}</div>`;
}

function tabMaking(task) {
  const i = task.idea || {};
  const w = task.work || {};
  const up = w.upstream;
  const rv = w.reviews || {};
  const latestReview = rv["v2-reviews"] || rv.reviews;
  const review = Array.isArray(latestReview) ? latestReview[latestReview.length - 1] : latestReview;
  return `
  <h2 style="margin-top:0">1 · The idea</h2>
  <div class="card">
    <p><b>${mdInline(i.title)}</b></p>
    <p class="muted">${mdInline(i.user_story)}</p>
    <p>${mdInline(i.summary)}</p>
    ${i.behaviors ? `<h3>Behaviours the tests must pin down</h3><ul class="small">${i.behaviors.map((b) => `<li>${mdInline(b)}</li>`).join("")}</ul>` : ""}
    <dl class="kv" style="margin-top:10px">
      ${i.interactions ? `<dt>Interacts with</dt><dd>${i.interactions.map(esc).join(", ")}</dd>` : ""}
      ${i.new_public_api ? `<dt>New public API</dt><dd class="mono">${i.new_public_api.map(esc).join(", ")}</dd>` : ""}
      ${i.modules ? `<dt>Modules</dt><dd class="mono">${i.modules.map(esc).join(", ")}</dd>` : ""}
      <dt>Screens</dt><dd>bug fix: ${i.is_bug_fix ? "yes" : "no"} · already supported: ${i.already_supported ? "yes" : "no"} · realism ${esc(i.realism)}/3 · size ${esc(i.size)}</dd>
    </dl>
  </div>

  <h2>2 · Implementation by the agent</h2>
  <p class="small muted">${plural(task.metrics.agent_turns, "turn")}, ${plural(task.metrics.agent_test_runs, "test run")}, ${fmt(task.metrics.seconds, 0)} s. The agent's tools: an editor, code search and a test runner, all inside the task container.</p>
  ${transcriptView(w.transcript || [])}

  <h2>3 · Verification in a clean container</h2>
  <div class="grid two">${(w.verifications || []).map((v) => `
    <div class="card"><div style="display:flex;justify-content:space-between;gap:8px"><b>Round ${v.round}</b>${v.ok ? `<span class="chip ok">passed</span>` : `<span class="chip bad">sent back to the agent</span>`}</div>
      ${(v.problems || []).length ? `<ul class="small">${v.problems.map((p) => `<li>${esc(p)}</li>`).join("")}</ul>` : `<p class="small muted" style="margin-top:6px">${fmt(v.fail_to_pass)} new tests fail at the base commit and pass with the solution in each of three runs; no regressions.</p>`}
    </div>`).join("")}</div>

  <h2>4 · Not already upstream</h2>
  ${up ? `<div class="card small">The hidden tests were also run against upstream <span class="mono">main</span> (<span class="mono">${short(up.commit)}</span>):
     ${Object.entries(up.counts || {}).map(([k, v]) => `<span class="chip ${k === "passed" ? "bad" : "ok"}">${v} ${esc(k)}</span>`).join(" ")}
     ${up.apply_error ? `<div class="faint">patch: ${esc(up.apply_error)}</div>` : ""}
     — ${task.metrics.upstream_feature_tests_passing === 0 ? "none pass, so the feature does not exist upstream." : "some pass upstream."}</div>` : `<p class="muted small">No upstream check recorded.</p>`}

  <h2>5 · Instruction review</h2>
  ${review ? `<div class="card small">
     <div style="display:flex;gap:6px;flex-wrap:wrap;margin-bottom:8px">
       <span class="chip ${review.fair ? "ok" : "bad"}">${review.fair ? "fair" : "not fair"}</span>
       <span class="chip ${review.realistic ? "ok" : "warn"}">${review.realistic ? "realistic" : "unrealistic"}</span>
       <span class="chip ${review.leaks_solution ? "bad" : "ok"}">${review.leaks_solution ? "leaks solution" : "does not leak the solution"}</span>
       <span class="chip ${review.is_bug_fix ? "bad" : "ok"}">${review.is_bug_fix ? "bug fix" : "new feature"}</span>
       <span class="chip">${plural((review.unspecified_assertions || []).length, "unspecified assertion")}</span>
     </div>
     ${(review.issues || []).length ? `<ul>${review.issues.map((x) => `<li>${mdInline(x)}</li>`).join("")}</ul>` : `<p class="muted">No issues raised.</p>`}
   </div>` : `<p class="muted small">No review recorded.</p>`}
  ${Object.keys(w.instructions || {}).length ? `<details class="plain" style="margin-top:12px"><summary>Instruction drafts (${Object.keys(w.instructions).length})</summary>
     ${Object.entries(w.instructions).map(([n, t]) => `<div class="filehead">${esc(n)}</div>${code(t, "markdown", "short")}`).join("")}</details>` : ""}`;
}

function bindTab(task) {
  app.querySelectorAll("[data-file]").forEach((a) => a.addEventListener("click", () => {
    app.querySelectorAll("[data-file]").forEach((b) => b.classList.toggle("on", b === a));
    const v = document.getElementById("fileview");
    v.innerHTML = fileView(task, a.dataset.file);
    highlight(v);
  }));
}

// ------------------------------------------------------------------ live verifier (Pyodide)
const lab = {
  worker: null,
  seq: 0,
  pending: new Map(),
  queue: Promise.resolve(),
  status: "idle", // idle | starting | ready | error
  python: null,
  loadedRun: null,
  baseline: {},
  results: {},
  job: null,
  jobStart: 0,
  error: null,
  logLines: [],
  todo: 0,
  done: 0,
  listeners: new Set(),
  emit() { this.listeners.forEach((f) => f()); },
  call(cmd, args) {
    if (!this.worker) {
      this.worker = new Worker("lab-worker.js", { type: "module" });
      this.worker.onmessage = (e) => {
        if (e.data.log !== undefined) { this.log(e.data.log); return; }
        const p = this.pending.get(e.data.id);
        if (!p) return;
        this.pending.delete(e.data.id);
        e.data.ok ? p.res(e.data.result) : p.rej(new Error(e.data.error));
      };
      this.worker.onerror = (e) => { this.status = "error"; this.error = e.message || "the worker failed to start"; this.emit(); };
    }
    return new Promise((res, rej) => {
      const id = ++this.seq;
      this.pending.set(id, { res, rej });
      this.worker.postMessage({ id, cmd, args });
    });
  },
  log(s) {
    this.logLines.push(s);
    if (this.logLines.length > 600) this.logLines.splice(0, this.logLines.length - 600);
    const el = document.getElementById("lab-log");
    if (el) { el.textContent = this.logLines.join("\n"); el.scrollTop = el.scrollHeight; }
  },
  enqueue(label, fn) {
    this.todo++;
    this.emit();
    const p = this.queue.then(async () => {
      this.job = label; this.jobStart = performance.now(); this.emit();
      try { return await fn(); } finally { this.done++; this.job = null; if (this.done >= this.todo) { this.done = this.todo = 0; } this.emit(); }
    });
    this.queue = p.catch(() => {});
    return p;
  },
  async ensure(run) {
    if (this.status !== "ready") {
      this.status = "starting"; this.emit();
      this.log(`Loading Python (Pyodide ${PYODIDE_VERSION}) and pytest…`);
      try {
        const info = await this.call("init");
        this.python = info.python; this.status = "ready";
        this.log(`Python ${info.python} ready.`);
      } catch (err) { this.status = "error"; this.error = err.message; this.emit(); throw err; }
    }
    if (this.loadedRun !== run) {
      this.job = `Writing ${run} at its base commit into memory`; this.emit();
      const r = await this.call("loadRun", { run });
      this.loadedRun = run;
      this.log(`Repository written: ${r.files} files.`);
    }
    if (!this.baseline[run]) {
      this.job = "Baseline: running the whole suite at the base commit"; this.jobStart = performance.now(); this.emit();
      this.baseline[run] = await this.call("baseline");
      this.log(`Baseline: ${this.baseline[run].passing} of ${this.baseline[run].collected} tests pass in this browser.`);
    }
  },
  key: (run, task, which, mutant) => [run, task, which, mutant || ""].join("|"),
  trial(run, task, which, mutant) {
    const label = `${which === "mutant" ? `mutant ${mutant}` : which} · ${task}`;
    return this.enqueue(label, async () => {
      await this.ensure(run);
      this.job = label; this.jobStart = performance.now(); this.emit();
      this.log(`\n=== ${label}`);
      try {
        const r = await this.call("trial", { run, task, which, mutant });
        this.results[this.key(run, task, which, mutant)] = r;
        this.log(`=== reward ${r.reward} (${r.reason}) in ${r.seconds}s`);
        return r;
      } catch (err) {
        this.results[this.key(run, task, which, mutant)] = { error: err.message };
        this.log(`=== error: ${err.message}`);
        throw err;
      }
    });
  },
  start(run) { return this.enqueue("Starting the engine", () => this.ensure(run)); },
};
let labTicker = null;
let labClickHandler = null;

async function verifyPage(run, r) {
  const params = new URLSearchParams(location.hash.split("?")[1] || "");
  const tasks = run.tasks;
  const taskPys = {};
  let mutTask = params.get("task") && tasks.some((t) => t.name === params.get("task")) ? params.get("task") : tasks[0].name;
  let detailKey = null;
  const bc = run.browser_check;

  app.innerHTML = `
  <div class="crumbs">${esc(run.label)}</div>
  <h1>Verify it in your browser</h1>
  <p class="lede">Re-run Harbor's validation for these tasks right here: no server, no install. Your browser loads Python and pytest
    (<a href="https://pyodide.org">Pyodide</a> ${PYODIDE_VERSION}), writes <span class="mono">${esc(run.repo)}</span> at commit
    <span class="mono">${short(run.base.commit)}</span> into memory, adds a task's hidden tests, runs the <b>whole</b> test suite and grades it
    with the task's own <span class="mono">tests/harness/grade.py</span>, as <span class="mono">tests/test.sh</span> does inside Harbor's container.</p>
  <div class="grid two" style="margin-top:14px">
    <div class="card engine" id="engine"></div>
    <div class="card small">
      <b>What runs here, and what does not</b>
      <ul style="margin:6px 0 0;padding-left:1.2em">
        <li><b>nop</b> = the code at the base commit (must score 0.0), <b>oracle</b> = with <span class="mono">solution.patch</span> (must score 1.0),
          <b>mutant</b> = the solution with one defect (must score below 1.0).</li>
        <li>Grading is the verifier's: any regression test not passing → 0.0, otherwise the share of hidden tests passing.</li>
        <li>Each trial starts clean, as a new container would: the repository's modules are re-imported and logging,
          environment variables and the working directory are reset.</li>
        <li>A browser has no subprocesses, threads or terminal, so a baseline run first finds the regression tests that can run here
          (${bc ? `${fmt(bc.baseline?.passing)} of ${fmt(run.baseline?.pass_to_pass)}` : "most"}); all ${fmt(run.baseline?.pass_to_pass)} ran in Docker for the recorded results.</li>
      </ul>
      ${bc?.summary ? `<div class="callout ok" style="margin-top:10px">Before publishing, the same engine re-ran every trial of this run in Node.js:
        <b>${bc.summary.agree} of ${bc.summary.trials}</b> verdicts match Docker${bc.summary.disagreements?.length ? ` (differences: ${bc.summary.disagreements.map(esc).join("; ")})` : ""}.</div>` : ""}
    </div>
  </div>

  <div class="toolbar"><h2>Validation matrix</h2><div class="acts"><button class="primary" id="run-matrix">Run all ${tasks.length * 2} trials</button></div></div>
  <div class="table-wrap"><table>
    <thead><tr><th>Task</th><th class="c">nop · Harbor</th><th>nop · your browser</th><th class="c">oracle · Harbor</th><th>oracle · your browser</th></tr></thead>
    <tbody id="matrix"></tbody>
  </table></div>

  <div class="toolbar"><h2>Mutation testing</h2>
    <div class="acts"><select id="mut-task" aria-label="Task">${tasks.map((t) => `<option value="${esc(t.name)}" ${t.name === mutTask ? "selected" : ""}>${esc(t.name)}</option>`).join("")}</select>
    <button id="run-mutants">Run all mutants</button></div></div>
  <div class="table-wrap"><table>
    <thead><tr><th>Mutant</th><th>Change</th><th>Docker</th><th>Your browser</th></tr></thead>
    <tbody id="mutants"><tr><td colspan="4" class="muted">Loading…</td></tr></tbody>
  </table></div>

  <div id="detail"></div>

  <h2>Console</h2>
  <pre class="code console log" id="lab-log"></pre>`;

  const logEl = document.getElementById("lab-log");
  logEl.textContent = lab.logLines.join("\n") || "pytest output appears here.";

  async function taskPy(name) {
    if (!taskPys[name]) taskPys[name] = await getJSON(`data/${run.id}/py/${name}.json`);
    return taskPys[name];
  }

  function verdictCell(which, task, mutant, docker) {
    const k = lab.key(run.id, task, which, mutant);
    const res = lab.results[k];
    const btn = `<button data-run="${which}" data-task="${esc(task)}" data-mutant="${esc(mutant || "")}">${res ? "Run again" : "Run"}</button>`;
    if (!res) return `<div class="cell-run">${btn}</div>`;
    if (res.error) return `<div class="cell-run"><span class="chip bad">error</span><span class="why">${esc(res.error)}</span>${btn}</div>`;
    let verdict;
    if (which === "mutant") {
      const killed = res.reward < 1;
      verdict = `<span class="chip ${killed ? "ok" : "warn"}">${killed ? "caught" : "survived"}</span>`;
      if (docker !== undefined && docker !== null) verdict += ` <span class="agree ${killed === docker ? "yes" : "no"}">${killed === docker ? "same as Docker" : "differs from Docker"}</span>`;
    } else {
      verdict = `${rewardBadge(res.reward, which === "nop" ? 0 : 1)}`;
      if (docker !== undefined) verdict += ` <span class="agree ${res.reward === docker ? "yes" : "no"}">${res.reward === docker ? "same as Harbor" : "differs"}</span>`;
    }
    return `<div class="cell-run">${verdict}<span class="why">${esc(res.reason)} · ${fmt(res.seconds, 1)} s</span>
      <button class="link" data-detail="${esc(k)}">details</button>${btn}</div>`;
  }

  function renderEngine() {
    const el = document.getElementById("engine");
    if (!el) return;
    const b = lab.baseline[run.id];
    const dot = lab.status === "error" ? "err" : lab.job ? "busy" : lab.status === "ready" ? "ready" : "";
    const elapsed = lab.job ? ` · ${fmt((performance.now() - lab.jobStart) / 1000, 1)} s` : "";
    el.innerHTML = `
      <div class="engine-row"><span class="dot ${dot}"></span><b>${lab.status === "ready" ? `Python ${esc(lab.python)} · pytest` : lab.status === "starting" ? "Starting…" : lab.status === "error" ? "Engine error" : "Engine not started"}</b>
        ${lab.status === "idle" ? `<button class="primary" id="start">Start (downloads about 15 MB)</button>` : ""}</div>
      <ol class="steps">
        <li><span class="k">1</span><span>Load Python and pytest ${lab.status === "ready" ? "✓" : ""}</span></li>
        <li><span class="k">2</span><span>Write ${esc(run.repo)} @ ${short(run.base.commit)} into memory ${lab.loadedRun === run.id ? "✓" : ""}</span></li>
        <li><span class="k">3</span><span>Baseline run: ${b ? `${fmt(b.passing)} of ${fmt(b.collected)} tests pass here (${fmt(b.seconds, 1)} s) ✓` : "which regression tests can run in a browser"}</span></li>
        <li><span class="k">4</span><span>Graded trials: pick any cell below</span></li>
      </ol>
      ${lab.job ? `<div class="small"><b>Running:</b> ${esc(lab.job)}${elapsed}${lab.todo > 1 ? ` · ${lab.done + 1} of ${lab.todo}` : ""}</div>
        <div class="progress"><i style="width:${lab.todo ? Math.round((lab.done / lab.todo) * 100) : 0}%"></i></div>` : ""}
      ${lab.error ? `<div class="callout warn small">${esc(lab.error)}</div>` : ""}`;
    const s = document.getElementById("start");
    if (s) s.onclick = () => lab.start(run.id).catch(() => {});
  }

  function renderMatrix() {
    const tb = document.getElementById("matrix");
    if (!tb) return;
    tb.innerHTML = tasks.map((t) => `<tr>
      <td><a class="mono" href="${href(run.id, "tasks", t.name)}">${esc(t.name)}</a><div class="small muted">${plural(t.fail_to_pass, "hidden test")}</div></td>
      <td class="c">${rewardBadge(t.harbor.nop?.reward, 0)}</td><td>${verdictCell("nop", t.name, null, t.harbor.nop?.reward)}</td>
      <td class="c">${rewardBadge(t.harbor.oracle?.reward, 1)}</td><td>${verdictCell("oracle", t.name, null, t.harbor.oracle?.reward)}</td>
    </tr>`).join("");
  }

  async function renderMutants() {
    const tb = document.getElementById("mutants");
    if (!tb) return;
    const t = await taskPy(mutTask);
    if (!document.getElementById("mutants")) return;
    tb.innerHTML = t.mutants.map((m) => {
      const docker = m.equivalent ? `<span class="chip">equivalent</span>` : m.killed === true ? `<span class="chip ok">caught</span>` : m.killed === false ? `<span class="chip warn">survived</span>` : `<span class="chip">not counted</span>`;
      const runnable = !m.equivalent && m.edits && m.killed !== null && m.killed !== undefined;
      return `<tr><td class="mono small nowrap">${esc(m.mutant_id)}</td><td class="small">${esc(m.description)}<div class="faint">Docker: ${esc(m.note)}</div></td>
        <td>${docker}</td><td>${runnable ? verdictCell("mutant", mutTask, m.mutant_id, m.killed) : `<span class="small muted">not run (no behaviour change)</span>`}</td></tr>`;
    }).join("");
  }

  async function renderDetail() {
    const el = document.getElementById("detail");
    if (!el) return;
    const res = detailKey && lab.results[detailKey];
    if (!res || res.error) { el.innerHTML = ""; return; }
    const [, task, which, mutant] = detailKey.split("|");
    el.innerHTML = `<div class="toolbar"><h2>${esc(which === "mutant" ? `Mutant ${mutant}` : which)} · <span class="mono" style="font-size:16px">${esc(task)}</span></h2>
      <div class="acts"><button class="link" id="close-detail">close</button></div></div>
      <div class="card">
        <p>${rewardBadge(res.reward, which === "nop" ? 0 : which === "oracle" ? 1 : undefined)} <b>${esc(res.reason)}</b> · ${fmt(res.seconds, 1)} s</p>
        <p class="small muted">Regression tests checked here: ${fmt(res.p2pChecked)} of ${fmt(res.p2pTotal)}; not passing: ${fmt(res.p2pFailedCount)}.
          ${res.collectErrors?.length ? `Files that cannot be collected in a browser: ${res.collectErrors.map(esc).join(", ")}.` : ""}</p>
        <h3>Hidden feature tests</h3>
        <div class="testgrid">${res.f2p.map((x) => `<div class="t ${esc(x.outcome)}" title="${esc(x.id)}">${x.outcome === "passed" ? "✓" : "✗"} ${esc(x.id.split("::").slice(1).join("::"))}</div>`).join("")}</div>
        ${res.f2p.some((x) => x.failure) ? `<details class="plain" style="margin-top:10px"><summary>Failure output (${res.f2p.filter((x) => x.failure).length})</summary>
          ${res.f2p.filter((x) => x.failure).slice(0, 30).map((x) => `<div class="filehead">${esc(x.id)}</div>${code(x.failure, "python", "short log")}`).join("")}</details>` : ""}
        ${res.p2pFailed?.length ? `<h3>Regression tests not passing</h3><div class="testgrid">${res.p2pFailed.map((x) => `<div class="t failed" title="${esc(x.id)}">✗ ${esc(x.id)}</div>`).join("")}</div>
          <details class="plain" style="margin-top:10px"><summary>Failure output</summary>${res.p2pFailed.filter((x) => x.failure).slice(0, 10).map((x) => `<div class="filehead">${esc(x.id)}</div>${code(x.failure, "python", "short log")}`).join("")}</details>` : ""}
      </div>`;
    document.getElementById("close-detail").onclick = () => { detailKey = null; renderDetail(); };
    highlight(el);
  }

  const refresh = () => {
    if (!document.getElementById("engine")) { lab.listeners.delete(refresh); return; }
    renderEngine(); renderMatrix(); renderMutants(); renderDetail();
    const busy = !!lab.job || lab.status === "starting";
    document.getElementById("run-matrix").disabled = busy;
    document.getElementById("run-mutants").disabled = busy;
    app.querySelectorAll("[data-run]").forEach((b) => { b.disabled = busy; });
  };
  lab.listeners.clear();
  lab.listeners.add(refresh);
  clearInterval(labTicker);
  labTicker = setInterval(() => { if (lab.job && document.getElementById("engine")) renderEngine(); }, 250);

  if (labClickHandler) app.removeEventListener("click", labClickHandler);
  labClickHandler = onLabClick;
  app.addEventListener("click", onLabClick);
  function onLabClick(e) {
    if (!document.getElementById("engine")) return;
    const b = e.target.closest("[data-run]");
    if (b) {
      const { run: which, task, mutant } = b.dataset;
      lab.trial(run.id, task, which, mutant || null).then(() => { detailKey = lab.key(run.id, task, which, mutant || null); renderDetail(); }).catch(() => {});
      return;
    }
    const d = e.target.closest("[data-detail]");
    if (d) { detailKey = d.dataset.detail; renderDetail(); document.getElementById("detail").scrollIntoView({ behavior: "smooth", block: "start" }); }
  }
  document.getElementById("run-matrix").onclick = () => {
    for (const t of tasks) for (const which of ["nop", "oracle"]) lab.trial(run.id, t.name, which).catch(() => {});
  };
  document.getElementById("run-mutants").onclick = async () => {
    const t = await taskPy(mutTask);
    for (const m of t.mutants) if (!m.equivalent && m.edits && m.killed !== null && m.killed !== undefined) lab.trial(run.id, mutTask, "mutant", m.mutant_id).catch(() => {});
  };
  document.getElementById("mut-task").onchange = (e) => { mutTask = e.target.value; renderMutants(); };
  refresh();
}

// ------------------------------------------------------------------ ideation
async function ideasPage(run) {
  const p = run.profile || {};
  const groups = [
    ["selected", "Selected", "One per category; each became a task."],
    ["reserve", "Reserves", "Passed the screens; used if a selected idea fails verification."],
    ["rejected", "Rejected by the screens", ""],
    ["not selected", "Not selected", ""],
  ];
  const catHelp = Object.fromEntries((p.categories || []).map((c) => [c.id, c.help]));
  app.innerHTML = `
  <div class="crumbs">${esc(run.label)}</div>
  <h1>Ideation and selection</h1>
  <p class="lede">Claude read the repository and proposed ${run.ideas.length} feature ideas across the library's behaviour categories.
    Screens dropped bug fixes, features that exist here or upstream, and large or unrealistic ideas; one idea per category was selected,
    and a separate judge call confirmed the selected tasks are substantively different
    (${run.selection?.variation_check?.distinct ? "distinct, no overlapping pairs" : "see the report"}).</p>

  <h2>Library profile ${p.source === "config" ? `<span class="chip">written in the config</span>` : `<span class="chip ok">derived by Claude from the repository</span>`}</h2>
  <div class="card small">
    <dl class="kv">
      ${p.users ? `<dt>Users</dt><dd>${esc(p.users)}</dd>` : ""}
      ${p.test_helpers ? `<dt>Test helpers</dt><dd>${mdInline(p.test_helpers)}</dd>` : ""}
      ${p.interaction_examples ? `<dt>Interactions</dt><dd>${p.interaction_examples.map(esc).join(" · ")}</dd>` : ""}
    </dl>
    <h3>Variation categories (${(p.categories || []).length})</h3>
    <div class="table-wrap"><table><tbody>${(p.categories || []).map((c) => `<tr><td class="nowrap"><span class="chip cat">${esc(c.id)}</span></td><td>${esc(c.help)}</td>
      <td class="nowrap small">${run.tasks.some((t) => t.category === c.id) ? `<span class="chip ok">task</span>` : ""}</td></tr>`).join("")}</tbody></table></div>
  </div>
  ${groups.map(([status, title, sub]) => {
    const list = run.ideas.filter((i) => i.status === status);
    if (!list.length) return "";
    return `<h2>${title} (${list.length})</h2>${sub ? `<p class="small muted">${sub}</p>` : ""}
    <div class="grid two">${list.map((i) => `
      <div class="card idea">
        <div class="top"><span class="chip cat" title="${esc(catHelp[i.category] || "")}">${esc(i.category)}</span>
          ${i.task ? `<a class="small" href="${href(run.id, "tasks", i.task)}">open task →</a>` : ""}</div>
        <h4>${mdInline(i.title)}</h4>
        <div class="small muted">${mdInline(i.user_story)}</div>
        ${i.reject_reasons ? `<div class="small"><span class="chip bad">rejected</span> ${i.reject_reasons.map(esc).join("; ")}</div>` : ""}
        <details><summary class="small">Summary and behaviours</summary><p class="small" style="margin-top:6px">${mdInline(i.summary)}</p>
          <ul>${(i.behaviors || []).map((b) => `<li>${mdInline(b)}</li>`).join("")}</ul>
          <p class="small faint">realism ${esc(i.realism)}/3 · size ${esc(i.size)} · bug fix ${i.is_bug_fix ? "yes" : "no"} · already supported ${i.already_supported ? "yes" : "no"}</p></details>
      </div>`).join("")}</div>`;
  }).join("")}`;
}

// ------------------------------------------------------------------ report
async function reportPage(run) {
  const t = run.timings || {};
  const tmax = Math.max(...Object.values(t), 1);
  const u = run.llm_usage || {};
  const totals = ["requests", "input", "output", "cache_write", "cache_read"].map((k) => sum(Object.values(u).map((x) => x[k])));
  app.innerHTML = `
  <div class="crumbs">${esc(run.label)}</div>
  <h1>Run report</h1>
  <p class="muted">Started ${esc(run.started_at)}, finished ${esc(run.finished_at)} · environment <span class="mono small">${esc(run.environment_image)}</span></p>
  <div class="grid two">
    <div class="card"><h3 style="margin-top:0">Time per stage</h3>
      <div class="bars">${Object.entries(t).map(([k, v]) => `<div class="bar"><span>${esc(k)}</span><div class="track"><div class="fill" style="width:${(v / tmax) * 100}%"></div></div><span class="val">${fmt(v, 0)} s</span></div>`).join("")}</div>
      <p class="small muted" style="margin-top:10px">Ideas are implemented four at a time; mutants are graded four at a time.</p>
    </div>
    <div class="card"><h3 style="margin-top:0">Model use · <span class="mono">${esc(run.model)}</span></h3>
      <div class="table-wrap"><table><thead><tr><th>Stage</th><th class="num">Requests</th><th class="num">Output</th><th class="num">Cache write</th><th class="num">Cache read</th></tr></thead>
      <tbody>${Object.entries(u).map(([k, x]) => `<tr><td>${esc(k)}</td><td class="num">${fmt(x.requests)}</td><td class="num">${fmt(x.output)}</td><td class="num">${fmt(x.cache_write)}</td><td class="num">${fmt(x.cache_read)}</td></tr>`).join("")}
      <tr><td><b>Total</b></td><td class="num"><b>${fmt(totals[0])}</b></td><td class="num"><b>${fmt(totals[2])}</b></td><td class="num"><b>${fmt(totals[3])}</b></td><td class="num"><b>${fmt(totals[4])}</b></td></tr></tbody></table></div>
      <p class="small muted" style="margin-top:10px">Estimated cost <b>$${fmt(run.cost_usd, 2)}</b> at list prices. Counts are tokens; most input is read from the prompt cache.</p>
    </div>
  </div>
  <h2>REPORT.md</h2>
  <div class="card md">${md(run.report_md)}</div>
  <h2>pipeline.log</h2>
  ${code(run.pipeline_log || "", "plaintext", "log")}
  <h2>Config</h2>
  <p class="small muted">The only input. A new repository is a new config file; leave out <span class="mono">[profile]</span> and the factory derives it.</p>
  ${code(run.config_text || "", "ini")}`;
}

// ------------------------------------------------------------------ how to run
async function howtoPage() {
  const repo = index.repo_url;
  app.innerHTML = `
  <h1>Run it yourself</h1>
  <p class="lede">The factory is a Python command-line tool. It needs Docker (every test run and Harbor trial happens in a container),
    Python 3.12+ and Git; only the full <span class="mono">run</span> needs an Anthropic API key.</p>
  <h2>Install</h2>
  ${code(`git clone ${repo}.git\ncd innodata-task-factory\npython3.12 -m venv .venv\n.venv/bin/pip install -r requirements.lock && .venv/bin/pip install --no-deps -e .\ncp .env.example .env        # then put your ANTHROPIC_API_KEY in .env`, "bash")}
  <h2>Commands</h2>
  <div class="grid two">
    <div class="card"><h3 style="margin-top:0">Self-test, no API key</h3><p class="small muted">Pushes a hand-written fixture feature through verify → package → Harbor → mutation.</p>${code(".venv/bin/python -m factory selftest", "bash")}</div>
    <div class="card"><h3 style="margin-top:0">Full run</h3><p class="small muted">Five tasks plus evidence for pallets/click 8.5.1: about 25 minutes and $13 of model use.</p>${code(".venv/bin/python -m factory run --run-dir runs/click-8.5.1", "bash")}</div>
    <div class="card"><h3 style="margin-top:0">Validate any folder of tasks</h3><p class="small muted">Harbor nop/oracle for every task folder.</p>${code(".venv/bin/python -m factory validate output/tasks --evidence runs/check", "bash")}</div>
    <div class="card"><h3 style="margin-top:0">Another repository</h3><p class="small muted">Copy <span class="mono">configs/click.toml</span>, change <span class="mono">[repo]</span> and <span class="mono">[environment]</span>, leave out <span class="mono">[profile]</span>.</p>${code(".venv/bin/python -m factory run --config configs/itsdangerous.toml --run-dir runs/itsdangerous-2.2.0", "bash")}</div>
  </div>
  <h2>In Docker</h2>
  <p class="small muted">The runner talks to the host's Docker daemon; mount the project at the same absolute path it has on the host.</p>
  ${code(`docker build -t task-factory .\ndocker run --rm -v /var/run/docker.sock:/var/run/docker.sock -v "$PWD":"$PWD" -w "$PWD" --env-file .env task-factory run --run-dir runs/click-8.5.1`, "bash")}
  <h2>Read more</h2>
  <ul>
    <li><a href="${repo}#readme">README</a>: results, output layout, reuse</li>
    <li><a href="${repo}/blob/main/docs/TECHNICAL.md">docs/TECHNICAL.md</a>: design decisions, assumptions, reused components, models, variation strategy</li>
    <li><a href="${repo}/blob/main/docs/DEMO.md">docs/DEMO.md</a>: the walkthrough</li>
    <li><a href="${repo}/tree/main/output">output/</a>: the submitted tasks and evidence; <a href="${repo}/tree/main/examples/itsdangerous-2.2.0">examples/itsdangerous-2.2.0/</a>: the reuse run</li>
  </ul>`;
}

// ------------------------------------------------------------------ start
async function main() {
  index = await getJSON("data/index.json");
  document.getElementById("repo-link").href = index.repo_url;
  if (index.built_from) {
    document.getElementById("built").innerHTML = ` (built from <a class="mono" href="${esc(index.repo_url)}/tree/${esc(index.built_from)}">main@${short(index.built_from)}</a>)`;
  }
  runSelect.innerHTML = index.runs.map((r) => `<option value="${esc(r.id)}">${esc(r.label)}${r.kind === "Submitted run" ? " (submitted)" : ""}</option>`).join("");
  runSelect.addEventListener("change", () => {
    const cur = parseRoute();
    const page = cur.page === "task" || cur.task ? "tasks" : cur.page;
    location.hash = page === "overview" || page === "howto" ? href(runSelect.value) : href(runSelect.value, page);
  });
  app.addEventListener("click", (e) => {
    const tr = e.target.closest("tr[data-go]");
    if (tr && !e.target.closest("a,button")) location.hash = tr.dataset.go;
  });
  window.addEventListener("hashchange", route);
  route();
}
main().catch((err) => { app.innerHTML = `<div class="callout warn">Could not load the site data: ${esc(err.message)}</div>`; });
