from pathlib import Path

import pytest

from factory.agent_tools import Workspace


@pytest.fixture
def ws(tmp_path: Path) -> Workspace:
    (tmp_path / "src" / "click").mkdir(parents=True)
    (tmp_path / "src" / "click" / "types.py").write_text("A = 1\nB = 2\n")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_old.py").write_text("def test_x():\n    pass\n")
    (tmp_path / "pyproject.toml").write_text("[project]\n")
    return Workspace(tmp_path, ["src/click"], "tests", sandbox=None)


def call(ws, **inp):
    return ws.editor(inp)


def test_view_file_with_line_numbers(ws):
    out, err = call(ws, command="view", path="/repo/src/click/types.py")
    assert not err and "     1\tA = 1" in out


def test_str_replace_in_source(ws):
    out, err = call(ws, command="str_replace", path="/repo/src/click/types.py", old_str="B = 2", new_str="B = 3")
    assert not err and (ws.root / "src/click/types.py").read_text() == "A = 1\nB = 3\n"


def test_str_replace_must_be_unique(ws):
    (ws.root / "src/click/types.py").write_text("x\nx\n")
    out, err = call(ws, command="str_replace", path="src/click/types.py", old_str="x", new_str="y")
    assert err and "2 times" in out


def test_existing_tests_are_read_only(ws):
    out, err = call(ws, command="str_replace", path="/repo/tests/test_old.py", old_str="pass", new_str="assert 1")
    assert err and "read-only" in out


def test_new_test_file_allowed_and_editable(ws):
    out, err = call(ws, command="create", path="/repo/tests/test_new_feature.py", file_text="def test_a():\n    pass\n")
    assert not err
    out, err = call(ws, command="str_replace", path="/repo/tests/test_new_feature.py", old_str="pass", new_str="assert True")
    assert not err


def test_other_files_rejected(ws):
    out, err = call(ws, command="str_replace", path="/repo/pyproject.toml", old_str="[project]", new_str="[x]")
    assert err


def test_escape_rejected(ws):
    out, err = call(ws, command="view", path="/repo/../../etc/passwd")
    assert err
    out, err = call(ws, command="view", path="/etc/passwd")
    assert err


def test_insert(ws):
    out, err = call(ws, command="insert", path="/repo/src/click/types.py", insert_line=1, insert_text="C = 0")
    assert not err and (ws.root / "src/click/types.py").read_text() == "A = 1\nC = 0\nB = 2\n"


def test_search(ws):
    out, err = ws.search({"pattern": r"B = \d", "path": "/repo/src"})
    assert not err and "src/click/types.py:2: B = 2" in out
