# Walkthrough demo (video script, about 6 minutes)

Record the terminal and an editor side by side. Commands are run from the project root.

## 1. The problem (30 s)
- Track 1 asks for a pipeline, not hand-written tasks: one repository at a real commit in, five varied
  feature tasks in Harbor format out, each proven valid.
- Show `configs/click.toml`: pallets/click, release 8.5.1, model, five tasks.

## 2. The machinery without a model (60 s)
```bash
.venv/bin/python -m factory selftest
```
- Point at the log lines: base commit resolved to 40 characters, image pinned by digest, baseline of
  2,434 regression tests, fixture verified, Harbor nop 0.0 and oracle 1.0, mutants killed.

## 3. A real run (90 s, sped up)
```bash
.venv/bin/python -m factory run --run-dir runs/click-8.5.1
```
- Show `runs/click-8.5.1/ideas.json`: 14 ideas across categories.
- Show `selection.json`: rejected ideas with reasons, the five selected, the variation judge's verdict.
- Show `work/<idea>/agent_transcript.jsonl`: the agent reading code, editing, running tests.
- Show a `verification-1.json` that failed and the repaired `verification-2.json` (if the run had one).

## 4. One task package (90 s)
- `tasks/<task>/instruction.md`: the only thing the evaluated agent sees.
- `task.toml`: `base_commit` (40 characters), repository, licence, category.
- `environment/Dockerfile`: pinned image, exact commit.
- `tests/test.sh`: restores `tests/`, applies the hidden tests, runs the whole suite, grades.
- `tests/fail_to_pass.json` and `pass_to_pass.json`: measured, not declared.

## 5. Validation evidence (60 s)
```bash
.venv/bin/python -m factory validate output/tasks
```
- Every task: nop 0.0, oracle 1.0.
- Open `REPORT.md`: validation matrix, mutation scores and surviving mutants, model usage and cost.

## 6. Close (30 s)
- Five tasks, five different behaviour categories, all validated; no manual fixes.
- Run it in Docker with one command (README, "Run in Docker").
