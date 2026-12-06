"""Mutation testing: do the hidden tests notice a deliberately broken implementation?

Three kinds of mutant are built from each reference solution:
  * hunk drop  - the solution with one source hunk left out (a partial implementation)
  * operator   - one token flipped on a line the solution added (== -> !=, and -> or,
                 True -> False, removing `not`, < -> <=, 0 <-> 1, in -> not in, is -> is not, + <-> -)
  * deletion   - one simple statement the solution added replaced by `pass`
Each mutant is graded exactly like a Harbor trial. A mutant is "killed" when its reward is
below 1.0.

A hunk drop that only removes docstrings, comments or annotation-only declarations cannot
change behaviour (an equivalent mutant). Those are detected by comparing normalised syntax
trees, reported, and left out of the score. Other survivors are listed for a person to judge.
"""

from __future__ import annotations

import ast
import io
import json
import random
import re
import tokenize
import zlib
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from pathlib import Path

from .harness.grade import grade
from .repo import GitError, Repo, git
from .sandbox import Sandbox

OP_SWAPS = {"==": "!=", "!=": "==", "<": "<=", "<=": "<", ">": ">=", ">=": ">", "+": "-", "-": "+"}
NAME_SWAPS = {"and": "or", "or": "and", "True": "False", "False": "True"}
SIMPLE_STATEMENTS = (ast.Assign, ast.AugAssign, ast.AnnAssign, ast.Expr, ast.Return, ast.Raise,
                     ast.Assert, ast.Delete)


@dataclass
class Mutant:
    mutant_id: str
    kind: str          # "hunk_drop" | "operator" | "deletion"
    file: str
    line: int
    description: str
    patch: str = ""
    single_hunk: str = ""          # hunk drops: the dropped hunk as its own patch
    equivalent: bool = False       # no runtime code change (docstring/comment/annotation only)
    reward: float | None = None
    killed: bool | None = None
    note: str = ""


# ------------------------------------------------------------------ helpers
def _split_patch(patch: str) -> list[tuple[str, list[str]]]:
    """[(file header, [hunk, ...]), ...] for a unified git diff."""
    files: list[tuple[str, list[str]]] = []
    for chunk in re.split(r"(?m)^(?=diff --git )", patch):
        if not chunk.strip():
            continue
        parts = re.split(r"(?m)^(?=@@ )", chunk)
        files.append((parts[0], parts[1:]))
    return files


def _path_of(header: str) -> str:
    m = re.search(r"^\+\+\+ b/(.+)$", header, re.M)
    return m.group(1) if m else "?"


def _is_overload(node: ast.AST) -> bool:
    """A typing @overload stub: replaced at runtime by the real definition that follows it."""
    if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        return False
    return any((isinstance(d, ast.Name) and d.id == "overload") or (isinstance(d, ast.Attribute) and d.attr == "overload")
               for d in node.decorator_list)


def normalized_ast(src: str) -> str:
    """AST dump without what cannot change behaviour: docstrings, type annotations (annotation-only
    statements, parameter and return annotations) and @overload stubs.

    Assumes the library does not read its own annotations at runtime (true for Click and itsdangerous;
    not for, e.g., pydantic models or dataclass field declarations)."""
    tree = ast.parse(src)
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            node.returns = None
            a = node.args
            for arg in [*a.posonlyargs, *a.args, *a.kwonlyargs, a.vararg, a.kwarg]:
                if arg is not None:
                    arg.annotation = None
        body = getattr(node, "body", None)
        if not isinstance(body, list):
            continue
        if body and isinstance(body[0], ast.Expr) and isinstance(getattr(body[0], "value", None), ast.Constant) \
                and isinstance(body[0].value.value, str):
            body = body[1:]
        body = [n for n in body if not (isinstance(n, ast.AnnAssign) and n.value is None and n.simple)
                and not _is_overload(n)]
        node.body = body or [ast.Pass()]
    return ast.dump(tree, include_attributes=False)


def _added_lines(solution_patch: str) -> dict[str, set[int]]:
    added: dict[str, set[int]] = {}
    for header, hunks in _split_patch(solution_patch):
        path = _path_of(header)
        if not path.endswith(".py"):
            continue
        lines = added.setdefault(path, set())
        for hunk in hunks:
            new_line = int(re.match(r"@@ -\d+(?:,\d+)? \+(\d+)", hunk).group(1))
            for row in hunk.splitlines()[1:]:
                if row.startswith("+"):
                    lines.add(new_line)
                    new_line += 1
                elif row.startswith(" "):
                    new_line += 1
    return added


# ------------------------------------------------------------------ hunk drops
def hunk_drop_mutants(solution_patch: str, source_dirs: list[str]) -> list[Mutant]:
    files = _split_patch(solution_patch)
    out = []
    for fi, (header, hunks) in enumerate(files):
        path = _path_of(header)
        if not any(path.startswith(d) for d in source_dirs) or "new file mode" in header:
            continue  # docs/changelog change no behaviour; dropping a whole new file is a different mutant
        for hi, hunk in enumerate(hunks):
            rebuilt = []
            for fj, (h2, hunks2) in enumerate(files):
                kept = [h for k, h in enumerate(hunks2) if not (fj == fi and k == hi)]
                if kept:
                    rebuilt.append(h2 + "".join(kept))
            if not rebuilt:
                continue  # dropping the only hunk is the nop run, already checked by Harbor
            line = int(re.match(r"@@ -\d+(?:,\d+)? \+(\d+)", hunk).group(1))
            first = next((l[1:].strip() for l in hunk.splitlines()[1:] if l.startswith("+") and l[1:].strip()), "")
            out.append(Mutant(f"hunk-{fi}-{hi}", "hunk_drop", path, line,
                              f"drop hunk at {path}:{line} (first added line: {first[:80]!r})",
                              patch="".join(rebuilt), single_hunk=header + hunk))
    return out


def mark_equivalent(solved: Path, mutants: list[Mutant]) -> None:
    """In a worktree holding the full solution, reverse each dropped hunk and compare syntax trees."""
    for m in mutants:
        f = solved / m.file
        if not m.file.endswith(".py") or not f.exists():
            continue
        before = f.read_text()
        try:
            git(solved, "apply", "-R", "--whitespace=nowarn", "-", input=m.single_hunk)
            after = f.read_text()
            git(solved, "apply", "--whitespace=nowarn", "-", input=m.single_hunk)
            m.equivalent = normalized_ast(before) == normalized_ast(after)
        except (GitError, SyntaxError):
            f.write_text(before)
        if m.equivalent:
            m.note = "equivalent: the hunk only changes docstrings, comments, type annotations or @overload stubs"


# ------------------------------------------------------------ operator flips
def _sites(src: str, lines: set[int]) -> list[tuple[int, int, int, str, str]]:
    """(line, col_start, col_end, replacement, description) for every mutable token on added lines."""
    sites = []
    try:
        toks = list(tokenize.generate_tokens(io.StringIO(src).readline))
    except (tokenize.TokenError, SyntaxError):
        return sites
    for i, tok in enumerate(toks):
        (row, c0), (row2, c1) = tok.start, tok.end
        if row not in lines or row != row2:
            continue
        nxt = toks[i + 1] if i + 1 < len(toks) else None
        if tok.type == tokenize.OP and tok.string in OP_SWAPS:
            sites.append((row, c0, c1, OP_SWAPS[tok.string], f"{tok.string} -> {OP_SWAPS[tok.string]}"))
        elif tok.type == tokenize.NAME and tok.string in NAME_SWAPS:
            sites.append((row, c0, c1, NAME_SWAPS[tok.string], f"{tok.string} -> {NAME_SWAPS[tok.string]}"))
        elif tok.type == tokenize.NAME and tok.string == "not" and nxt is not None and nxt.start[0] == row:
            sites.append((row, c0, nxt.start[1], "", "remove `not`"))
        elif tok.type == tokenize.NAME and tok.string == "is" and not (nxt and nxt.string == "not"):
            sites.append((row, c0, c1, "is not", "is -> is not"))
        elif tok.type == tokenize.NAME and tok.string == "in" and not (i > 0 and toks[i - 1].string == "not"):
            sites.append((row, c0, c1, "not in", "in -> not in"))
        elif tok.type == tokenize.NUMBER and tok.string in ("0", "1"):
            rep = "1" if tok.string == "0" else "0"
            sites.append((row, c0, c1, rep, f"{tok.string} -> {rep}"))
    return sites


def _deletion_sites(src: str, lines: set[int]) -> list[tuple[int, int, str]]:
    """(first line, last line, description) of simple statements written entirely on added lines."""
    try:
        tree = ast.parse(src)
    except SyntaxError:
        return []
    docstrings = set()
    for node in ast.walk(tree):
        body = getattr(node, "body", None)
        if isinstance(body, list) and body and isinstance(body[0], ast.Expr) \
                and isinstance(getattr(body[0], "value", None), ast.Constant) and isinstance(body[0].value.value, str):
            docstrings.add(id(body[0]))
    sites = []
    for node in ast.walk(tree):
        if not isinstance(node, SIMPLE_STATEMENTS) or id(node) in docstrings:
            continue
        if isinstance(node, ast.AnnAssign) and node.value is None:
            continue
        first, last = node.lineno, node.end_lineno or node.lineno
        if all(n in lines for n in range(first, last + 1)):
            sites.append((first, last, f"delete `{type(node).__name__.lower()}` statement"))
    return sorted(sites)


def code_mutants(repo: Repo, solved: Path, solution_patch: str, source_dirs: list[str]) -> list[Mutant]:
    """Operator flips and statement deletions on the lines the solution added (worktree holds the solution)."""
    out = []
    for path, lines in _added_lines(solution_patch).items():
        if not any(path.startswith(d) for d in source_dirs):
            continue
        file = solved / path
        original = file.read_text()
        rows = original.splitlines(keepends=True)
        candidates = []
        for n, (row, c0, c1, rep, desc) in enumerate(_sites(original, lines)):
            text = rows[row - 1]
            new_line = text[:c0] + rep + text[c1:]
            candidates.append((f"op-{Path(path).stem}-{row}-{n}", "operator", row,
                               rows[: row - 1] + [new_line] + rows[row:],
                               f"{desc} at {path}:{row}: {text.strip()[:90]!r} -> {new_line.strip()[:90]!r}"))
        for n, (first, last, desc) in enumerate(_deletion_sites(original, lines)):
            indent = re.match(r"\s*", rows[first - 1]).group(0)
            candidates.append((f"del-{Path(path).stem}-{first}-{n}", "deletion", first,
                               rows[: first - 1] + [f"{indent}pass\n"] + rows[last:],
                               f"{desc} at {path}:{first}: {rows[first - 1].strip()[:90]!r}"))
        for mid, kind, row, new_rows, desc in candidates:
            mutated = "".join(new_rows)
            try:
                compile(mutated, path, "exec")
            except SyntaxError:
                continue
            file.write_text(mutated)
            patch = repo.diff(solved, exclude=["tests"])
            file.write_text(original)
            out.append(Mutant(mid, kind, path, row, desc, patch=patch))
    return out


# ------------------------------------------------------------------- runner
def run_mutation(repo: Repo, sandbox: Sandbox, task_dir: Path, worktree: Path, source_dirs: list[str],
                 limit: int, seed: int, workers: int = 4) -> dict:
    solution = (task_dir / "solution" / "solution.patch").read_text()
    test_patch = (task_dir / "tests" / "test.patch").read_text()
    f2p = json.loads((task_dir / "tests" / "fail_to_pass.json").read_text())
    p2p = json.loads((task_dir / "tests" / "pass_to_pass.json").read_text())

    solved = repo.worktree(worktree)
    git(solved, "apply", "--whitespace=nowarn", "-", input=solution)

    hunks = hunk_drop_mutants(solution, source_dirs)
    mark_equivalent(solved, hunks)
    code = code_mutants(repo, solved, solution, source_dirs)
    rng = random.Random(seed ^ zlib.crc32(task_dir.name.encode()))
    room = max(0, limit - sum(1 for h in hunks if not h.equivalent))
    if len(code) > room:
        code = sorted(rng.sample(code, room), key=lambda m: (m.file, m.line, m.mutant_id))
    mutants = hunks + code

    def run(m: Mutant) -> Mutant:
        if m.equivalent:
            return m
        r = sandbox.run_suite([m.patch, test_patch])
        if r.apply_error:
            m.note = "did not apply (hunks depend on each other); not counted"
            return m
        g = grade(r.results, f2p, p2p)
        m.reward, m.killed = g["reward"], g["reward"] < 1.0
        m.note = g["reason"]
        return m

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        mutants = list(pool.map(run, mutants))

    counted = [m for m in mutants if m.killed is not None]
    killed = [m for m in counted if m.killed]
    return {
        "task": task_dir.name,
        "mutants": len(counted),
        "killed": len(killed),
        "score": round(len(killed) / len(counted), 3) if counted else None,
        "equivalent": [m.description for m in mutants if m.equivalent],
        "by_kind": {
            k: {"mutants": sum(1 for m in counted if m.kind == k), "killed": sum(1 for m in killed if m.kind == k)}
            for k in ("hunk_drop", "operator", "deletion")
        },
        "survivors": [m.description for m in counted if not m.killed],
        "details": [{k: v for k, v in asdict(m).items() if k not in ("patch", "single_hunk")} for m in mutants],
    }
