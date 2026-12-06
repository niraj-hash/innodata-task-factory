from factory.mutate import _added_lines, _sites, hunk_drop_mutants

PATCH = """diff --git a/src/pkg/m.py b/src/pkg/m.py
--- a/src/pkg/m.py
+++ b/src/pkg/m.py
@@ -1,2 +1,4 @@
 def f(x):
-    return x
+    if x is None and not flag:
+        return 0
+    return x == 1
@@ -10,1 +12,2 @@ def g():
     pass
+    y = "a == b"  # == in a comment
"""


def test_added_lines():
    assert _added_lines(PATCH) == {"src/pkg/m.py": {2, 3, 4, 13}}


def test_sites_skip_strings_and_comments():
    src = 'def f(x):\n    if x is None and not flag:\n        return 0\n    return x == 1\n' + "\n" * 8 + '    pass\n    y = "a == b"  # == in a comment\n'
    descs = [s[4] for s in _sites(src, {2, 3, 4, 13})]
    assert "is -> is not" in descs and "and -> or" in descs and "remove `not`" in descs
    assert "0 -> 1" in descs and "== -> !=" in descs and "1 -> 0" in descs
    # line 13 only has == inside a string and a comment: no site there
    assert all(s[0] != 13 for s in _sites(src, {2, 3, 4, 13}))


def test_hunk_drop_keeps_other_hunks():
    mutants = hunk_drop_mutants(PATCH, ["src/pkg"])
    assert len(mutants) == 2
    assert "@@ -10,1" in mutants[0].patch and "@@ -1,2" not in mutants[0].patch


from factory.mutate import _deletion_sites, normalized_ast


def test_docstring_and_annotation_changes_are_equivalent():
    a = 'class C:\n    """Doc."""\n    x: int\n    def f(self):\n        """More doc."""\n        return 1\n'
    b = 'class C:\n    def f(self):\n        return 1\n'
    assert normalized_ast(a) == normalized_ast(b)
    assert normalized_ast(a) != normalized_ast(a.replace("return 1", "return 2"))


def test_deletion_sites_only_on_added_lines_and_not_docstrings():
    src = 'def f(x):\n    """Doc."""\n    y = x + 1\n    log(y)\n    return y\n'
    sites = _deletion_sites(src, {2, 3, 4})
    assert [s[0] for s in sites] == [3, 4]


def test_parameter_and_return_annotations_are_behaviour_neutral():
    from factory.mutate import normalized_ast

    before = "def f(x: int, *a: str, k: int = 1, **kw: dict) -> int:\n    return x\n"
    after = "def f(x, *a, k=1, **kw):\n    return x\n"
    assert normalized_ast(before) == normalized_ast(after)
    assert normalized_ast(before) != normalized_ast(before.replace("k: int = 1", "k: int = 2"))


def test_overload_stubs_are_behaviour_neutral():
    from factory.mutate import normalized_ast

    real = "import typing as t\n\ndef f(x):\n    return x\n"
    with_stub = ("import typing as t\n\n@t.overload\ndef f(x: int) -> int: ...\n\n"
                 "def f(x):\n    return x\n")
    assert normalized_ast(real) == normalized_ast(with_stub)
