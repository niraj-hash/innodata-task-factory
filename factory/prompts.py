"""Every prompt the factory sends, in one place."""

from __future__ import annotations

import json
import math

from .models import FeatureIdea, RepoProfile


def repo_context(repo_slug: str, ref: str, commit: str, source: str, tests: str, changelog: str,
                 docs: str, upstream: str) -> str:
    """The large shared system block. Identical text for every call, so it is cached once."""
    return f"""You are an expert maintainer of the open-source Python library {repo_slug}.
All work happens against release {ref}, commit {commit}. Below is the complete library source at
that commit, an overview of its tests, recent changelog entries, the documentation index, and what
upstream changed after this commit.

<repository_source>
{source}
</repository_source>

<tests_overview>
{tests}
</tests_overview>

<changelog_recent>
{changelog}
</changelog_recent>

<docs_index>
{docs}
</docs_index>

<upstream_after_base>
{upstream}
</upstream_after_base>"""


IDEATE_ROLE = """You design realistic feature-development tasks for a coding benchmark. Each task asks an
engineer to add new behaviour to this library, starting from the commit above. Bug fixes are out of
scope. The engineer only sees a written requirement; hidden tests then check the behaviour."""


PROFILE_PROMPT = """Before any tasks are designed, describe this library's domain for the task factory.

- users: who uses the library, as a short noun phrase.
- test_helpers: the fixtures and helpers the existing tests use that new feature tests should reuse
  (name them as they appear in the tests overview).
- interaction_examples: 4-6 existing features that new features most often have to cooperate with.
- categories: {k} variation axes for feature tasks. Each is a KIND of behaviour change in this library
  (what changes for users), not a file or module, and broad enough to hold several clearly different
  feature ideas. Together they should cover the library's public behaviour, and two tasks from different
  categories should differ in behaviour, rules and interactions, not only in names. Leave out areas the
  maintainers say they decline (see the docs and <upstream_after_base>). ids are snake_case."""


def ideate_prompt(n: int, profile: RepoProfile) -> str:
    cats = "\n".join(f"- {c.id}: {c.help}" for c in profile.categories)
    spread = min(7, len(profile.categories))
    per_cat = max(2, math.ceil(n / len(profile.categories)))
    per_cat_text = "two" if per_cat == 2 else str(per_cat)
    return f"""Propose {n} candidate feature tasks for this library.

Spread them across these categories (at least one idea in each of {spread} or more categories, at most
{per_cat_text} in any one):
{cats}

Every idea must be:
- NEW behaviour or a deliberate change of behaviour: not a bug fix, not a refactor, not docs-only.
- Not already possible in the code above, and not something upstream added after the base commit
  (see <upstream_after_base>). Check the source before proposing.
- Something a maintainer could plausibly merge: consistent with the library's design and naming,
  useful to real {profile.users} (give the user story), and inside the scope the maintainers state in
  the docs and in <upstream_after_base> (ideas they say they decline are not realistic).
- Testable offline and deterministically with pytest ({profile.test_helpers}, plain function calls); no network,
  no real terminal, no timing sensitivity, no credentials, nothing that creates or exploits a
  security weakness.
- Small to medium: about 40-250 lines of library code, touching 1-3 source files.
- Precisely specifiable: the behaviours list must be concrete enough that two engineers would
  build compatible implementations (exact names, defaults, error type and the stable part of
  error messages).

Make the ideas substantively different from each other: different behaviour, rules and interactions,
not the same mechanism with different names. Include in `interactions` the existing features each one
has to cooperate with (for example {', '.join(profile.interaction_examples)}).

List in `new_identifiers` every new bare identifier the change introduces (class names, function
names, new keyword-argument names); they are checked against upstream."""


SELECT_VARIATION_PROMPT = """Here are the feature tasks selected for one repository. Judge whether they are substantively
different from each other: different behaviour, rules or interactions, not just renamed or reworded
versions of the same mechanism. List any pairs that are too similar.

{ideas}"""


IMPLEMENT_ROLE = """You are implementing one feature in this repository as a clean, reviewable pull request. The
repository is checked out at /repo (base commit as above). Tools:
- str_replace_based_edit_tool: view and edit files (paths like /repo/{source_dir}/...).
- run_tests: run pytest in the project's Docker image against your working tree.
- search_code: regex search.

Rules:
- Change library code only under {source_dirs}. Existing test files are read-only.
- Write the tests in ONE new file: {test_file}. Do not edit docs or the changelog.
- Follow the project's style, naming and typing conventions; keep the public API small and consistent.
- Tests: 8-20 focused tests, each checking one observable behaviour from the brief. Use the existing
  fixtures and helpers ({test_helpers}). They must be
  deterministic and offline: no sleeps, network, real terminals or reliance on dict/set ordering.
- Each new test must FAIL on the original code and PASS with your implementation. Reach new APIs through
  the package (for example `{package}.NewThing` inside the test body, or a local import inside the test
  function) rather than a module-level import, so that on the original code each test fails on its own.
- Assert on behaviour a written spec can pin down: return values, exit codes, raised exception types,
  and short stable fragments of messages. Do not assert whole help pages or long messages verbatim.
- Run your new test file and then the whole suite (["{test_dir}", "-q"]) before you finish; everything must pass.
- When done, reply with a short summary: the final public API (exact signatures and defaults) and each
  behaviour rule as implemented, including the exact message fragments your tests check."""


def implement_prompt(idea: FeatureIdea) -> str:
    brief = idea.model_dump(mode="json", include={
        "title", "category", "user_story", "summary", "behaviors", "interactions", "new_public_api", "modules", "test_plan"})
    return f"""Implement this feature and its tests.

<feature_brief>
{json.dumps(brief, indent=1)}
</feature_brief>

You may refine details of the brief when the code shows a better fit (for example the exact name of a
parameter), but keep every behaviour in it. Start by reading the code you will change."""


REPAIR_PROMPT = """{feedback}

Fix the implementation and/or the new test file so that the independent check passes, then run the new
test file and the whole suite again. Do not weaken tests just to make them pass on the original code;
a test that passes on the original code does not test the feature. Reply with the updated summary."""


INSTRUCT_ROLE = """You write the task statement (instruction.md) for a coding benchmark. The engineer solving the task
sees ONLY this statement and the repository at the base commit. Hidden tests will then check their work."""


def instruct_prompt(idea: FeatureIdea, summary: str, solution_patch: str, tests: str, package: str) -> str:
    return f"""Write instruction.md for the feature below.

<idea>
{idea.title}
{idea.user_story}
</idea>

<implementer_summary>
{summary}
</implementer_summary>

<reference_solution_patch>
{solution_patch}
</reference_solution_patch>

<hidden_tests>
{tests}
</hidden_tests>

Requirements for instruction.md:
- Write it like a well-specified GitHub feature request from a maintainer: a title line ("# ..."),
  the motivation in 2-4 sentences, then the required behaviour.
- It must state everything the hidden tests check: public names and where they are exposed
  (for example `{package}.Foo`), signatures, parameter names and defaults, return values, exit codes,
  exception types, and the exact message fragments the tests assert on (quote them in backticks).
- Every assertion in the hidden tests must follow from the statement. Do not leave a tested detail
  for the engineer to guess.
- Do not reveal the solution: no implementation code, no diff, no mention of private helpers or
  internal structure the tests do not depend on. Do not mention the hidden tests, test files or
  test names. A short usage example of the public API is fine.
- Say that existing behaviour must keep working where the feature touches existing features.
- Ask only for what the reference solution does. Do not request changelog entries, documentation
  pages or anything else outside the library source that the reference solution does not change.
- Aim for 250-700 words of Markdown. Output only the Markdown document."""


REVIEW_ROLE = """You are a strict reviewer of coding-benchmark tasks. A task is fair only if a competent engineer who
reads the instruction (and nothing else) can pass every hidden test without guessing."""


def review_prompt(instruction: str, solution_patch: str, tests: str) -> str:
    return f"""Review this task.

<instruction_md>
{instruction}
</instruction_md>

<reference_solution_patch>
{solution_patch}
</reference_solution_patch>

<hidden_tests>
{tests}
</hidden_tests>

Check, assertion by assertion, that each expectation in the hidden tests follows from instruction.md
(names, signatures, defaults, return values, exception types, exit codes, quoted message fragments).
List every expectation that does not. Also flag every requirement in instruction.md that the reference
solution does not meet (for example a changelog entry or documentation it does not add): such a
requirement makes the task unfair. Check that instruction.md does not leak implementation code or
the tests, that the task is new behaviour rather than a bug fix, and that it is realistic for this
library. If the task is not fair or leaks the solution, write the full corrected instruction.md in
`revised_instruction` (same style; add the missing details, remove leaks); otherwise leave it empty."""
