"""Run configuration, read from a TOML file (see configs/click.toml)."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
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
class Config:
    repo: RepoConfig
    environment: EnvironmentConfig
    model: ModelConfig
    factory: FactoryConfig
    path: Path

    @staticmethod
    def load(path: str | Path) -> "Config":
        path = Path(path).resolve()
        with open(path, "rb") as fh:
            raw = tomllib.load(fh)
        return Config(
            repo=RepoConfig(**raw["repo"]),
            environment=EnvironmentConfig(**raw["environment"]),
            model=ModelConfig(**raw["model"]),
            factory=FactoryConfig(**raw["factory"]),
            path=path,
        )
