"""A model-free end-to-end check of the pipeline machinery, for any configured repository.

Builds one small hand-written fixture task (a `format_count` helper in a new module
`<package>._tf_selftest`) through the same verify -> package -> Harbor validate -> mutation path the
generated tasks use. It needs Docker and Harbor but no API key, so it is the first thing to run on a
new machine or a new repository config.
"""

from __future__ import annotations

from pathlib import Path

MODULE = "_tf_selftest"

FIXTURE_SOURCE = '''"""Fixture module added by the Task Factory selftest."""


def format_count(count: int, singular: str, plural: str | None = None) -> str:
    """Return ``count`` followed by the singular or plural noun.

    ``plural`` defaults to ``singular + "s"``. Negative counts raise ``ValueError``.
    """
    if count < 0:
        raise ValueError("count must not be negative")
    if plural is None:
        plural = singular + "s"
    noun = singular if count == 1 else plural
    return f"{count} {noun}"
'''

FIXTURE_TESTS = '''import pytest


def _format_count():
    from {package}.{module} import format_count

    return format_count


def test_singular():
    assert _format_count()(1, "file") == "1 file"


def test_default_plural():
    assert _format_count()(3, "file") == "3 files"


def test_zero_is_plural():
    assert _format_count()(0, "file") == "0 files"


def test_explicit_plural():
    assert _format_count()(2, "child", "children") == "2 children"


def test_negative_rejected():
    with pytest.raises(ValueError):
        _format_count()(-1, "file")
'''

FIXTURE_INSTRUCTION = """# Add `{package}.{module}.format_count`

Add a module `{package}.{module}` with a helper `format_count(count, singular, plural=None)`.

- It returns a string: the count, one space, then the noun.
- The singular noun is used only when `count == 1`; any other count (including 0) uses the plural.
- `plural` defaults to `singular + "s"`.
- A negative `count` raises `ValueError`.
"""


def fixture_texts(package: str) -> tuple[str, str]:
    """(tests, instruction) for this repository's import name."""
    return (FIXTURE_TESTS.format(package=package, module=MODULE),
            FIXTURE_INSTRUCTION.format(package=package, module=MODULE))


def test_path(test_dir: str) -> str:
    return f"{test_dir}/test_selftest_format_count.py"


def write_fixture(worktree: Path, source_dir: str, test_dir: str, package: str) -> None:
    (worktree / source_dir / f"{MODULE}.py").write_text(FIXTURE_SOURCE)
    (worktree / test_path(test_dir)).write_text(fixture_texts(package)[0])
