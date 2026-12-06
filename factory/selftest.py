"""A model-free end-to-end check of the pipeline machinery.

Builds one small hand-written fixture task (a `click.utils.format_count` helper) through the
same verify -> package -> Harbor validate -> mutation path the generated tasks use. It needs
Docker and Harbor but no API key, so it is the first thing to run on a new machine.
"""

from __future__ import annotations

from pathlib import Path

FIXTURE_SOURCE = '''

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

from click.utils import format_count


def test_singular():
    assert format_count(1, "file") == "1 file"


def test_default_plural():
    assert format_count(3, "file") == "3 files"


def test_zero_is_plural():
    assert format_count(0, "file") == "0 files"


def test_explicit_plural():
    assert format_count(2, "child", "children") == "2 children"


def test_negative_rejected():
    with pytest.raises(ValueError):
        format_count(-1, "file")
'''

FIXTURE_INSTRUCTION = """# Add `click.utils.format_count`

Add a helper `format_count(count, singular, plural=None)` to `click.utils`.

- It returns a string: the count, one space, then the noun.
- The singular noun is used only when `count == 1`; any other count (including 0) uses the plural.
- `plural` defaults to `singular + "s"`.
- A negative `count` raises `ValueError`.
"""


def write_fixture(worktree: Path) -> None:
    utils = worktree / "src" / "click" / "utils.py"
    utils.write_text(utils.read_text() + FIXTURE_SOURCE)
    (worktree / "tests" / "test_selftest_format_count.py").write_text(FIXTURE_TESTS)
