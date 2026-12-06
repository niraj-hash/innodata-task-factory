"""Data shapes passed between stages. The pydantic models double as structured-output schemas."""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field


class Category(str, Enum):
    """Variation axes. Each selected task must come from a different category."""

    PARAM_TYPE = "parameter_type"            # a new ParamType / value conversion
    PARAM_RULES = "parameter_rules"          # constraints between options/arguments
    PARAM_SOURCES = "parameter_sources"      # where values come from: env vars, defaults, default_map
    COMMAND_STRUCTURE = "command_structure"  # groups, chaining, aliases, dispatch
    HELP_OUTPUT = "help_output"              # help/usage/error rendering
    SHELL_COMPLETION = "shell_completion"
    TERMINAL_UI = "terminal_ui"              # prompts, confirm, progress bar, style, pager
    TESTING_UTILS = "testing_utils"          # CliRunner and friends
    CONTEXT_LIFECYCLE = "context_lifecycle"  # Context, callbacks, resources, invoke


class FeatureIdea(BaseModel):
    slug: str = Field(description="kebab-case id, 3-6 words, e.g. 'duration-param-type'")
    title: str = Field(description="One line, imperative, like a GitHub issue title")
    category: Category
    user_story: str = Field(description="Who needs this and why, in 2-3 sentences")
    summary: str = Field(description="What the feature does, 3-6 sentences")
    behaviors: list[str] = Field(description="Observable rules the finished feature must follow, one per item (4-9 items)")
    interactions: list[str] = Field(description="Existing Click features this one must work with (e.g. envvar, default_map, help)")
    new_public_api: list[str] = Field(description="New public names or parameters, e.g. 'click.Duration', 'Option(exclusive_with=...)'")
    new_identifiers: list[str] = Field(description="Bare identifiers the change introduces (class, function, keyword argument names), used for the upstream check")
    modules: list[str] = Field(description="Source files expected to change, e.g. 'src/click/types.py'")
    test_plan: list[str] = Field(description="Feature tests to write, one line each (6-14 items)")
    is_bug_fix: bool = Field(description="True if this mainly fixes existing behaviour (such ideas are rejected)")
    already_supported: bool = Field(description="True if Click at the base commit can already do this")
    realism: int = Field(description="1-5: how likely a real Click maintainer would accept this PR")
    size: str = Field(description="'small' (<80 lines of source), 'medium' (80-250) or 'large' (>250)")


class IdeaBatch(BaseModel):
    ideas: list[FeatureIdea]


class TaskReview(BaseModel):
    """LLM review of a finished task: is the instruction a fair, complete spec for the hidden tests?"""

    fair: bool = Field(description="Every assertion in the hidden tests follows from instruction.md")
    unspecified_assertions: list[str] = Field(description="Test expectations that instruction.md does not pin down")
    leaks_solution: bool = Field(description="instruction.md gives away implementation code or the test code")
    is_bug_fix: bool
    realistic: bool
    issues: list[str]
    revised_instruction: str = Field(description="Full corrected instruction.md if fair is false or leaks_solution is true, else empty")


class VariationCheck(BaseModel):
    distinct: bool = Field(description="True if every pair of tasks differs in behaviour, rules or interactions, not only names or wording")
    overlapping_pairs: list[str] = Field(description="Pairs of slugs that are too similar, as 'a <> b: reason'")
