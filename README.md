# Innodata AI Hackathon, Track 1: Coding Task Factory

A pipeline that reads one supplied repository at a real release commit and produces
**feature-development tasks** in the **Harbor 0.25** format, each proven valid by Harbor's
validation matrix (nop → 0.0, oracle → 1.0) and by mutation testing.

Starting repository: **pallets/click** at release **8.5.1**,
commit `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1` (configurable in `configs/click.toml`).

```
repo @ release commit
  └─ snapshot     build the task image, run the suite twice → pass_to_pass (2,434 tests)
  └─ ideate       Claude proposes 14 feature ideas across 9 categories
  └─ screen       drop bug fixes, existing/upstream features, large or unrealistic ideas
  └─ select       one idea per category, low overlap; Claude double-checks variation
  └─ implement    Claude agent edits a worktree + writes tests (tools: editor, run_tests, search)
  └─ verify       clean container: tests fail without the solution, pass with it (3×), no regressions
                  ↺ failures go back to the same agent session (up to 3 repair rounds)
  └─ instruct     Claude writes instruction.md; a reviewer checks every test assertion is specified
  └─ package      Harbor task folder
  └─ validate     harbor run -a nop (expect 0.0) and -a oracle (expect 1.0)
  └─ mutate       hunk drops + operator flips; each mutant graded like a Harbor trial
  └─ report       REPORT.md + metrics.json
```

## Results of the submitted run (`output/`)

One run on Click 8.5.1 with Claude Opus 5.5: about 25 minutes end to end, about $13 of model use.

| Task | Category | Feature tests | nop | oracle | Mutants caught |
|---|---|---|---|---|---|
| `click-duration-param-type`: `click.Duration` type (`1h30m` → timedelta) | parameter type | 30 | 0.0 | 1.0 | 23/24 |
| `click-option-conflicts-with`: `Option(conflicts_with=...)` | rules between parameters | 20 | 0.0 | 1.0 | 24/24 |
| `click-group-default-command`: `Group(default_command=...)` | command structure | 18 | 0.0 | 1.0 | 24/24 |
| `click-context-show-envvar-setting`: context-wide `show_envvar` | help output | 16 | 0.0 | 1.0 | 18/19 |
| `click-bool-type-value-completion`: shell completion for `BOOL` values | shell completion | 19 | 0.0 | 1.0 | 5/5 |

- Every feature test fails on 8.5.1 and on upstream `main` (so none of the features exist upstream) and
  passes with the reference solution three runs in a row; all 2,434 regression tests keep passing.
- Both surviving mutants delete a final `return None` / `return False` whose caller only tests
  truthiness, so neither can change behaviour.
- No manual fixes. The instruct + review stage was re-run once with a stricter prompt (instructions may
  not ask for a changelog entry the reference solution does not add); see `output/run/REPORT.md`.
- `output/tasks/` = the five task packages; `output/evidence/` = Harbor and mutation results;
  `output/run/` = report, ideas, selection, agent transcripts, every verification round, model-call log.

## Requirements

- Docker (running). Every test run and every Harbor trial happens in a container.
- Python 3.12+, Git.
- An Anthropic API key for the `run` command (`selftest` and `validate` need none).

## Quick start

```bash
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.lock && .venv/bin/pip install --no-deps -e .
cp .env.example .env        # then put your ANTHROPIC_API_KEY in .env
```

```bash
.venv/bin/python -m factory selftest      # no API key: fixture task through verify → package → Harbor → mutation
```

```bash
.venv/bin/python -m factory run --run-dir runs/click-8.5.1    # full pipeline: 5 tasks + evidence
```

```bash
.venv/bin/python -m factory validate output/tasks --evidence runs/check   # Harbor nop/oracle for any folder of tasks
```

A run resumes where it stopped: each stage caches its output in the run folder.

## Run in Docker

The runner talks to the host's Docker daemon. Mount the project at the same absolute path
it has on the host, so the paths the factory hands to Docker are valid host paths:

```bash
docker build -t task-factory .
```

```bash
docker run --rm -v /var/run/docker.sock:/var/run/docker.sock -v "$PWD":"$PWD" -w "$PWD" --env-file .env task-factory run --run-dir runs/click-8.5.1
```

## Output

```
runs/<name>/
  tasks/<task-id>/            Harbor task packages (the deliverable)
    instruction.md            the only file the evaluated agent sees
    task.toml                 [metadata] base_commit (40 chars), repository, license, category ...
    environment/Dockerfile    python:3.12-slim pinned by digest; fetches exactly the base commit
    solution/solve.sh, solution.patch
    tests/test.sh             restores tests/ to the base commit, applies test.patch, runs the full suite, grades
    tests/test.patch          the hidden feature tests
    tests/fail_to_pass.json   measured: new tests (fail without the solution, pass with it)
    tests/pass_to_pass.json   measured: existing tests that pass in every clean baseline run
    tests/harness/            pytest outcome plugin + grader (reward rules of the guide)
    tests/feature_tests/      readable copy of the hidden tests (not used for grading)
  evidence/validation.json    Harbor results; evidence/harbor/... full Harbor job folders
  evidence/mutation/*.json    mutation testing per task
  work/<idea>/                agent transcript, every verification round, instruction drafts, reviews
  llm/                        every model request/response summary with token usage
  REPORT.md, metrics.json     run summary
```

See `docs/TECHNICAL.md` for design decisions, assumptions, reused components, models and the
variation strategy, and `docs/DEMO.md` for the walkthrough (`scripts/demo.sh` steps through it).
