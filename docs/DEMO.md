# Walkthrough demo (video script, about 7 minutes)

Record the terminal (macOS: Cmd+Shift+5, "Record Selected Portion"). Start Docker, then run:

```bash
scripts/demo.sh
```

It pauses before every step; press Enter when you have said the narration below. The model-free steps
and the Harbor re-check take about 2 minutes in total. It writes only to `runs/` (git-ignored).
`DEMO_FULL_RUN=1 scripts/demo.sh` also starts a fresh full run (needs `ANTHROPIC_API_KEY`, about
25 minutes and $13; record it and speed it up).

## 1. Input (30 s)
- Track 1 asks for a pipeline, not hand-written tasks: one repository at a real commit in, five varied
  feature tasks in Harbor format out, each proven valid.
- `configs/click.toml`: pallets/click, release 8.5.1, model Claude Opus 5.5, five tasks.

## 2. The machinery without a model (60 s)
- `selftest` pushes a hand-written fixture feature through the same verify → package → Harbor →
  mutation stages: base commit resolved to 40 characters, image pinned by digest, baseline of 2,434
  regression tests, Harbor nop 0.0 and oracle 1.0, every mutant killed.

## 3. The submitted run (90 s)
- 3a: Claude proposed 14 ideas across nine behaviour categories.
- 3b: screens dropped one (low realism); one task per category was selected; a separate judge call
  confirmed the five are substantively different.
- 3c: the implementation agent reads code, edits `src/click`, writes a test file and runs the suite, all
  inside the container sandbox.
- 3d: verification found a test that already passed on the original code; the agent rewrote it and the
  second round passed. Fail-to-pass and pass-to-pass are measured, never declared.

## 4. One task package (90 s)
- `instruction.md`: the only thing the evaluated agent sees.
- `task.toml`: `base_commit` (40 characters), repository, licence, category.
- `environment/Dockerfile`: pinned image, exact commit.
- `tests/test.sh`: restores `tests/` to the base commit, applies the hidden tests, runs the whole suite,
  grades. 20 fail-to-pass and 2,434 pass-to-pass tests for this task.

## 5. Validation evidence (60 s)
- Harbor re-runs nop and oracle for all five tasks live: every nop is 0.0, every oracle 1.0.
- Mutation testing: 94 of 96 mutants caught; the two survivors only delete a final falsy `return`
  whose result is tested for truthiness, so they cannot change behaviour.

## 6. Reuse: same engine, another repository (60 s)
- `configs/itsdangerous.toml`: only the repository and its test packages are written; there is no profile.
- 6b: the factory read pallets/itsdangerous and derived eight variation categories of its own.
- 6c: the selftest runs live on the new repository with no code change.
- 6d: the full run on itsdangerous produced validated tasks with the same code that made the Click tasks.

## 7. Close (30 s)
- Five tasks, five behaviour categories, all validated, every feature test fails on upstream `main`,
  no manual fixes, about $13 of model use for the whole run.
- A reusable factory: a new repository is a config file (Python + pytest today; other languages need a
  test adapter). One-command Docker run in the README; design and assumptions in `docs/TECHNICAL.md`.
