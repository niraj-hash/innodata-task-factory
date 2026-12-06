# Technical explanation

## 1. What the factory does

Input: a config file naming one repository and a real release commit (pallets/click 8.5.1 for the
submission). Output: feature-development task packages in the Harbor 0.25 format, plus the evidence that
each one is valid. Nothing in a task package is written by hand; the pipeline writes every file.
The factory is not tied to Click: everything repository-specific lives in the config, and what the config
leaves out is derived from the repository (section 3a).

| Stage | Who | What it produces |
|---|---|---|
| snapshot | code | the task image (pinned base image + exact commit), `pass_to_pass` from two clean full-suite runs |
| profile | config or Claude | the library's users, test helpers, typical interactions and 6-9 variation categories: taken from the config's `[profile]`, or derived from the repository when the config has none |
| ideate | Claude (structured output) | 14 candidate features with behaviours, interactions, new identifiers, test plan |
| screen | code | rejects bug fixes, already-supported or large ideas, low realism, identifiers that appeared upstream after the base commit |
| select | code + Claude | one idea per category with low file/identifier overlap; a Claude judge checks the set for real variation and over-similar pairs are swapped |
| implement | Claude agent (tool use) | source change + one new test file, in a git worktree |
| verify | code | in a clean container: the new tests fail without the solution, pass with it three times in a row, and no existing test breaks |
| repair | Claude agent | verification failures go back into the same agent session (up to 3 rounds) |
| upstream check | code | the hidden tests are run against upstream `main`; any passing test means the feature exists upstream and the task is dropped |
| instruct + review | Claude | `instruction.md`; a separate review call checks every test assertion is specified and nothing leaks; revised up to twice |
| package | code | the Harbor task folder |
| validate | Harbor | `harbor run -a nop` (expect 0.0) and `-a oracle` (expect 1.0) for every task |
| mutate | code | hunk-drop, operator-flip and statement-deletion mutants of each reference solution, graded like Harbor trials |
| report | code | `REPORT.md`, `metrics.json` |

A failed idea is replaced by the best reserve from a category not yet used, so the final set stays varied.

## 2. Design decisions

**Measured, never declared.** `fail_to_pass` and `pass_to_pass` are computed from test runs, not taken
from the model. `pass_to_pass` is every test that passes in two clean baseline runs (2,434 of 2,459 at
8.5.1; the rest are skips and one xfail). `fail_to_pass` is every test that is new in the solved run.

**One grader everywhere.** A small pytest plugin (`tests/harness/tf_report.py`) records each test's final
outcome; `grade.py` applies the guide's reward rules. The pipeline's own verification, the Harbor verifier
and mutation testing all use the same two files, so they cannot disagree.

**Reward rules** (`grade.py`): any `pass_to_pass` test not passing → 0.0; otherwise the passing share of
`fail_to_pass`. A test that is missing (deleted, deselected, uncollectable) counts as not passing. If
pytest never finishes the reward is 0.0; a `null` reward therefore only comes from Harbor itself
(environment crash), as the guide describes.

**Verifier integrity** (`tests/test.sh`):
1. saves the agent's full diff as evidence (`/logs/verifier/agent.patch`);
2. restores `tests/` exactly to the base commit (`git checkout <base> -- tests` + `git clean`), so an agent
   cannot weaken or delete existing tests;
3. applies the hidden `test.patch`;
4. runs the whole suite with `--continue-on-collection-errors`, so a feature test module that cannot import a
   not-yet-existing name fails on its own while every regression test still runs (this is what makes the
   nop run "feature tests fail, regression tests pass");
5. grades.

**Same image everywhere.** `environment/Dockerfile` pins `python:3.12-slim` by digest, fetches exactly the
base commit (`git fetch --depth 1 origin <sha>`, then asserts `HEAD == <sha>`), and installs the package in
editable mode with a pinned pytest. The pipeline builds this same Dockerfile for its own checks, so a
pass in the pipeline means a pass under Harbor. `less` is installed because Click's pager tests call it.

**Tests run offline.** Every sandbox run uses `--network none`; a test that needs the network fails
verification.

**Agent confinement.** The implementing agent's text editor resolves every path inside the worktree; it may
change files under `src/click` and create new `tests/test_*.py` files, and nothing else. Existing tests are
read-only to it.

**Instructions ask only for what the reference does.** The writer may not request changelog entries or
docs pages the reference solution does not add, and the reviewer treats any such request as unfair.
(The first run's instructions asked for changelog entries; the instruct + review stage was re-run for all
five tasks with this rule, using `python -m factory reinstruct`. Implementations and tests were not
touched, and both versions of every instruction are kept as evidence.)

**Mutation testing.** Three operators: drop one source hunk of the solution (a partial implementation),
flip one token on a line the solution added (`==`/`!=`, `and`/`or`, `True`/`False`, remove `not`,
`<`/`<=`, `+`/`-`, `0`/`1`, `in`/`not in`, `is`/`is not`), or replace one added simple statement with
`pass`. At most 24 per task (seeded sample). A hunk drop whose file has the same syntax tree once
docstrings, type annotations (annotation-only declarations, parameter and return annotations) and
`@overload` stubs are ignored cannot change behaviour; it is reported as equivalent and not scored. This
assumes the library does not read its own annotations at runtime, which holds for Click and itsdangerous. Every mutant is graded with the same grader Harbor's verifier uses.

**Resumable.** Each stage writes its result into the run folder (`baseline.json`, `ideas.json`,
`selection.json`, `work/<idea>/state.json`, ...) and is skipped on a re-run.

## 3. Variation strategy

Variation is enforced at three points:
1. **Ideation** asks for ideas across the repository's behaviour categories (for Click, nine written in
   `configs/click.toml`: parameter types, rules between parameters, value sources, command structure, help
   output, shell completion, terminal UI, testing utilities, context lifecycle), at most two per category,
   each with its own behaviours and interactions.
2. **Selection** takes at most one task per category and rejects pairs that share both files and new
   identifiers (Jaccard thresholds relaxed only if fewer than five tasks qualify).
3. **A judge call** reads the selected tasks' behaviour lists and names pairs that differ only in naming or
   wording; such a pair is broken by swapping in a reserve from an unused category.

The categories describe what kind of behaviour changes, not which file is touched, so two tasks in
different categories differ in rules and interactions, not only in names.

## 3a. Reuse: pointing the factory at another repository

A repository is described by one config file (`configs/<name>.toml`):
- `[repo]`: URL, release ref, upstream branch, licence, source and test folders, docs; optionally the
  import name, changelog file and house-style test files (each has an automatic default).
- `[environment]`: base image, system packages, extra pip packages for the test suite.
- `[profile]` (optional): users, test helpers, typical interactions and variation categories. Whatever is
  missing is derived by Claude from the repository's source, tests, docs and upstream history in a
  `profile` stage, saved as `profile.json` in the run and shown in `REPORT.md`. A person can pin any field.

No code names Click any more. The prompts take the package name, test helpers and categories from the
profile, and the selftest fixture is written into whatever package the config names. Click keeps its
hand-written profile, so its categories are exactly those of the submitted run. Its prompts differ from
the run's in one phrase (the ideation prompt now names the `runner` fixture as well as CliRunner).

**Proof on a second repository.** `configs/itsdangerous.toml` points the same code at pallets/itsdangerous
2.2.0 with no `[profile]` (results in `examples/itsdangerous-2.2.0/`, see section 9). Only `[repo]` and
`[environment]` were written. The selftest passes there unchanged, and the full run derived eight
categories of its own (signing algorithms, key rotation, expiry rules, serialization, token format,
errors, unsafe/inspection APIs, serializer configuration).

**Languages.** The language adapter is the part that runs tests: the Dockerfile template, the pytest
outcome plugin, the agent's `run_tests` tool and the Python-aware mutation operators. One adapter exists
(Python + pytest). A config naming another language is refused with a clear message rather than failing
halfway. A zod (vitest) or jsoncpp (ctest) adapter needs those four pieces: a Node or C++ image template,
a JSON/JUnit outcome reader feeding the same grader, a test command, and token-level mutation operators
(hunk drops already work for any language).

## 4. Assumptions

- Click 8.5.1 (commit `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`, 6 Nov 2026) is the starting point:
  the latest release tag, and its suite passes in the task image.
- "Not upstream" means: not in Click's `main` branch at the time of the run. Checked three ways: the model
  sees upstream's commits, changelog and docs changes after the base commit; new identifiers are checked
  with `git grep` on `main`; and each task's hidden tests are run against `main`.
- Upstream's own docs (added after 8.5.1) say Click declines colour/theme/UI-customisation features; the
  ideation prompt includes those docs, so such ideas count as unrealistic.
- The verifier may use the network-free system Python of the task image; Harbor's own agents may still use
  the network during the agent phase (the task does not restrict it).
- Tasks need no credentials, no network at test time, and contain nothing security-sensitive.

## 5. Reused components

| Component | Use |
|---|---|
| Harbor 0.25 (`harbor` on PyPI) | task format and the nop/oracle validation runs |
| pytest 8.4.2 | test runner inside the task image |
| Docker | every test run and Harbor trial |
| Anthropic Python SDK 2.17 | all model calls |
| Click's own test suite and fixtures (`tests/conftest.py`) | regression tests; generated tests reuse its `runner` fixture |
| Git worktrees | one isolated checkout per task |

Written for this project: the pipeline, the sandbox, the pytest outcome plugin and grader, the verifier
script, the agent tools, mutation testing and the reports.

## 6. Models and tools declared

- **Claude Opus 5.5** (`claude-opus-5-5`) through the Claude API for every model step: ideation, variation
  judge, implementation agent, instruction writing and review. Adaptive thinking (always on for this model)
  with explicit effort (`high`), server-side refusal fallbacks (`fallbacks: "default"`, beta
  `server-side-fallback-2026-07-01`), structured outputs for ideas/reviews, prompt caching on the shared
  ~117k-token repository context, streaming for every request.
- The implementation agent uses Anthropic's text editor tool (`text_editor_20250728`) plus two custom tools
  (`run_tests`, `search_code`).
- **Claude Code** (Anthropic's coding agent) was used by the team to write this pipeline.

Token use and an estimated cost per stage are in each run's `REPORT.md`.

## 7. Validation evidence

For every run: `evidence/validation.json` (Harbor rewards, expected values, timings) and the full Harbor job
folders; `evidence/mutation/<task>.json` (every mutant, its reward, killed or survived);
`work/<idea>/verification-*.json` (each verification round, including failed ones that were repaired);
`work/<idea>/upstream_check.json`; `work/<idea>/agent_transcript.jsonl`; `llm/` (every model call).
Manual fixes, if any were ever needed, must be listed in `evidence/MANUAL_FIXES.md`; the report prints that
file or states that there were none.

## 8. Limitations

- Mutation testing uses simple operators. Hunk drops that only touch docstrings, type annotations or
  `@overload` stubs are recognised as equivalent automatically; any other survivor is listed for a person to judge (it may still be an
  equivalent mutant, or a real gap in the hidden tests).
- The fairness review is itself a model judgement. It is backed by the measured checks above, not a
  replacement for them.
- One language adapter (Python + pytest). Any Python + pytest repository works from a config file
  (shown on itsdangerous); zod (vitest) and jsoncpp (ctest) need an adapter (section 3a).

## 9. Results of the submitted run

| Measure | Value |
|---|---|
| Ideas proposed / rejected by screens / selected | 14 / 1 (low realism) / 5, one per category; variation judge: distinct |
| Tasks packaged | 5 of 5 selected, no replacements needed |
| Automatic repairs | 2 (a new test passed on the original code; the agent rewrote it) |
| Harbor nop / oracle | 0.0 / 1.0 for all five, re-checked on the exported copy |
| Upstream check | every feature test fails on upstream `main` |
| Mutation testing | 94 of 96 mutants caught; 10 docstring/annotation-only hunk drops recognised as equivalent |
| Reviewer verdict | fair, no leaks, for all five instructions |
| Model use | Claude Opus 5.5, about $13 at list prices (see `output/run/REPORT.md`) |
| Wall-clock | about 25 minutes including validation and mutation testing |

The two surviving mutants both replace a final falsy `return` with `pass`
(`Duration._parse` returning `None` from its last `except` branch, and `Option._should_show_envvar`
returning `False` as its fallback). Callers only test the result's truthiness, so the mutants are
equivalent; they are left visible in the report rather than filtered out.

### Reuse run: pallets/itsdangerous 2.2.0 (`examples/itsdangerous-2.2.0/`)

The same code pointed at a second repository through `configs/itsdangerous.toml`, which has no
`[profile]`. These tasks are reuse evidence, not part of the challenge outputs.

| Measure | Value |
|---|---|
| Profile | derived by Claude: 8 categories (signing algorithms, key rotation, expiry rules, serialization, token format, errors, unsafe/inspection APIs, serializer configuration) |
| Ideas / rejected / selected | 14 / 0 / 5, each from a different category; variation judge: distinct |
| Tasks | `max_age` accepts `timedelta`; a maximum payload size; `SignatureExpired` age attributes; signer key-index lookup; a `default_signer_kwargs` class attribute |
| Harbor nop / oracle | 0.0 / 1.0 for all five |
| Mutation testing | 64 of 67 caught; 3 survivors listed in the report (a `<=`/`<` boundary on the size limit, and two deleted `return None` statements) |
| Model use | about $4, about 9 minutes end to end, no repairs and no manual fixes |
