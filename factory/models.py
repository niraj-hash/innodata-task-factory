"""Data shapes passed between stages. The pydantic models double as structured-output schemas."""

from __future__ import annotations

from pydantic import BaseModel, Field


class CategorySpec(BaseModel):
    id: str = Field(description="snake_case id, e.g. 'parameter_rules'")
    help: str = Field(description="What kind of behaviour change belongs here, in one line, with examples")


class RepoProfile(BaseModel):
    """The library's domain, as the factory needs it. Comes from the config or is derived by the model."""

    users: str = Field(description="Who uses the library, as a short noun phrase, e.g. 'CLI authors'")
    test_helpers: str = Field(description="The fixtures and helpers the existing tests use that new tests should reuse")
    interaction_examples: list[str] = Field(description="4-6 existing features that new features most often have to cooperate with")
    categories: list[CategorySpec] = Field(description="6-9 variation axes: kinds of behaviour change, not files")

    def ids(self) -> list[str]:
        return [c.id for c in self.categories]


class FeatureIdea(BaseModel):
    slug: str = Field(description="kebab-case id, 3-6 words, e.g. 'duration-param-type'")
    title: str = Field(description="One line, imperative, like a GitHub issue title")
    category: str = Field(description="One of the category ids given in the request")
    user_story: str = Field(description="Who needs this and why, in 2-3 sentences")
    summary: str = Field(description="What the feature does, 3-6 sentences")
    behaviors: list[str] = Field(description="Observable rules the finished feature must follow, one per item (4-9 items)")
    interactions: list[str] = Field(description="Existing features of the library this one must work with")
    new_public_api: list[str] = Field(description="New public names or parameters, e.g. 'pkg.NewThing', 'SomeClass(new_option=...)'")
    new_identifiers: list[str] = Field(description="Bare identifiers the change introduces (class, function, keyword argument names), used for the upstream check")
    modules: list[str] = Field(description="Source files expected to change, as repository paths")
    test_plan: list[str] = Field(description="Feature tests to write, one line each (6-14 items)")
    is_bug_fix: bool = Field(description="True if this mainly fixes existing behaviour (such ideas are rejected)")
    already_supported: bool = Field(description="True if the library at the base commit can already do this")
    realism: int = Field(description="1-5: how likely a real maintainer of this library would accept this PR")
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
