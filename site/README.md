# Coding Task Factory: web explorer

A static site that shows the factory's runs (the submitted pallets/click 8.5.1 run and the
pallets/itsdangerous 2.2.0 reuse run) and re-runs their validation in the visitor's browser.

- Every number and file on the site is read from the run folders (`output/`,
  `examples/itsdangerous-2.2.0/`); nothing is typed in by hand.
- **Verify live** loads Python and pytest with [Pyodide](https://pyodide.org) 0.27.7, writes the
  repository at its base commit into memory, lays a task's hidden tests (and the reference solution, or a
  mutant of it) over it, runs the whole suite with the task's own `tests/harness/tf_report.py` plugin and
  grades it with the task's own `tests/harness/grade.py`, as `tests/test.sh` does inside Harbor.
- A browser has no subprocesses, threads or terminal, so a baseline run first finds which regression
  tests can run there (Click: 2,073 of 2,434; itsdangerous: all 297). Each trial starts from a clean
  interpreter state (modules, logging, environment, working directory), as a new container would.

## Build

This folder lives on the `gh-pages` branch next to the built site, so the submitted `main` branch stays
as it was. To rebuild, copy it to `site/` in a checkout of `main` (it reads `output/`, `examples/`,
`configs/` and `factory/mutate.py` from there) and run, from the repository root:

```bash
.venv/bin/python site/build.py          # site/dist/: static files + data/ from the run folders
cd site && npm install && node check.mjs  # re-run every trial under Pyodide, compare with Docker
cd .. && .venv/bin/python site/build.py   # again, so the pages show the cross-check
```

`build.py` rebuilds each graded mutant with `factory.mutate` (mutant ids are deterministic) and stores it
as line edits against the solved files; the recorded Docker verdicts come from `evidence/mutation/`.
`check.mjs` writes `browser-check/<run>.json`: every nop, oracle and mutant trial graded under Pyodide
next to its Docker result.

Serve `site/dist/` with any static file server (`python3 -m http.server -d site/dist`).
