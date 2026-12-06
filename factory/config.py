"""Run configuration, read from a TOML file (see configs/click.toml)."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class RepoConfig:
    name: str                  # short name, e.g. "click"
    slug: str                  # GitHub owner/name, e.g. "pallets/click"
    url: str                   # clone URL
    ref: str                   # tag or commit to start from, e.g. "8.5.1"
    upstream_branch: str       # branch checked for "already exists upstream", e.g. "main"
    license: str
    language: str
    source_dirs: list[str]     # where the library code lives, e.g. ["src/click"]
    test_dir: str              # e.g. "tests"
    docs: list[str]            # files/dirs given to the model as background, e.g. ["CHANGES.md", "docs"]
    package: str = ""          # import name; default: last part of the first source dir ("src/click" -> "click")
    changelog: str = ""        # changelog file; default: CHANGES/CHANGELOG/HISTORY/NEWS(.md|.rst|.txt) at the root
    style_tests: list[str] = field(default_factory=list)  # test files shown as house style; default: the largest

    @property
    def import_name(self) -> str:
        return self.package or self.source_dirs[0].rstrip("/").split("/")[-1]


@dataclass(frozen=True)
class EnvironmentConfig:
    base_image: str            # e.g. "python:3.12-slim"
    system_packages: list[str]
    pip_install: list[str]     # installed after `pip install -e .`


@dataclass(frozen=True)
class ModelConfig:
    name: str
    effort_ideate: str
    effort_implement: str
    effort_review: str


@dataclass(frozen=True)
class FactoryConfig:
    tasks: int                 # how many tasks to produce
    candidates: int            # how many ideas to ask for (over-generate, then select)
    max_agent_turns: int       # tool-use turns per implementation attempt
    max_repair_rounds: int     # verification-feedback rounds per task
    oracle_repeats: int        # how many times the oracle run is repeated to catch flaky tests
    mutants_per_task: int
    seed: int
    workers: int


@dataclass(frozen=True)
class ProfileConfig:
    """What the factory needs to know about the library's domain. Every field is optional: whatever is
    missing is derived by the model from the repository (the `profile` stage) and saved in the run."""

    users: str = ""                 # who uses the library, e.g. "authors of command-line tools"
    test_helpers: str = ""          # fixtures/helpers new tests should use
    interaction_examples: list[str] = field(default_factory=list)  # existing features new work must respect
    categories: list[dict] = field(default_factory=list)          # variation axes: [{id, help}, ...]

    def complete(self) -> bool:
        return bool(self.users and self.test_helpers and self.interaction_examples and len(self.categories) >= 5)


SUPPORTED_LANGUAGES = {"python"}   # one adapter today: Python + pytest (see docs/TECHNICAL.md, "Reuse")


@dataclass(frozen=True)
class Config:
    repo: RepoConfig
    environment: EnvironmentConfig
    model: ModelConfig
    factory: FactoryConfig
    path: Path
    profile: ProfileConfig = field(default_factory=ProfileConfig)

    @staticmethod
    def load(path: str | Path) -> "Config":
        path = Path(path).resolve()
        with open(path, "rb") as fh:
            raw = tomllib.load(fh)
        cfg = Config(
            repo=RepoConfig(**raw["repo"]),
            environment=EnvironmentConfig(**raw["environment"]),
            model=ModelConfig(**raw["model"]),
            factory=FactoryConfig(**raw["factory"]),
            path=path,
            profile=ProfileConfig(**raw.get("profile", {})),
        )
        if cfg.repo.language not in SUPPORTED_LANGUAGES:
            raise SystemExit(f"{path.name}: language {cfg.repo.language!r} has no adapter yet "
                             f"(supported: {', '.join(sorted(SUPPORTED_LANGUAGES))}).")
        return cfg
