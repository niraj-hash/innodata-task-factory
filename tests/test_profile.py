"""The repository profile: config-driven for Click, derivable for any other repository."""

from pathlib import Path

import pytest

from factory import prompts
from factory.config import Config, ProfileConfig
from factory.models import FeatureIdea, RepoProfile
from factory.stages import config_profile, screen

ROOT = Path(__file__).resolve().parents[1]


def _idea(slug: str, category: str) -> FeatureIdea:
    return FeatureIdea(
        slug=slug, title="t", category=category, user_story="u", summary="s", behaviors=["b"],
        interactions=[], new_public_api=[], new_identifiers=[], modules=["m.py"], test_plan=["t"],
        is_bug_fix=False, already_supported=False, realism=4, size="small")


class _NoUpstream:
    def symbol_status(self, symbol):
        return {"symbol": symbol, "added_upstream": False}


def test_click_config_is_a_complete_profile():
    cfg = Config.load(ROOT / "configs" / "click.toml")
    assert cfg.profile.complete()
    assert cfg.repo.import_name == "click"
    assert len(config_profile(cfg).ids()) == 9


def test_incomplete_profile_is_derived():
    assert not ProfileConfig().complete()
    assert not ProfileConfig(users="x", test_helpers="y", interaction_examples=["z"], categories=[{"id": "a", "help": "b"}]).complete()


def test_ideate_prompt_uses_the_profile_not_click():
    profile = RepoProfile(
        users="web developers", test_helpers="the `app` fixture", interaction_examples=["signing", "expiry"],
        categories=[{"id": f"axis_{i}", "help": f"help {i}"} for i in range(6)])
    text = prompts.ideate_prompt(14, profile)
    assert "axis_5: help 5" in text and "web developers" in text and "the `app` fixture" in text
    assert "signing, expiry" in text
    assert "at most\n3 in any one" in text      # 14 ideas over 6 categories need room for 3 each
    assert "Click" not in text and "CliRunner" not in text


def test_screen_rejects_unknown_categories():
    kept, rejected = screen([_idea("a", "known"), _idea("b", "invented")], _NoUpstream(), ["known"])
    assert [i.slug for i in kept] == ["a"]
    assert rejected[0]["reasons"] == ["unknown category (invented)"]


def test_unsupported_language_is_refused(tmp_path):
    text = (ROOT / "configs" / "click.toml").read_text().replace('language = "python"', 'language = "typescript"')
    path = tmp_path / "zod.toml"
    path.write_text(text)
    with pytest.raises(SystemExit, match="no adapter"):
        Config.load(path)
