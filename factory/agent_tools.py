"""Tools for the implementing agent, confined to one task's worktree.

* str_replace_based_edit_tool - Anthropic's text editor tool (view/create/str_replace/insert)
* run_tests                   - pytest inside the task's Docker image, network off
* search_code                 - regex search over the checkout

Write rules: library code under the configured source dirs may change; under tests/ only new
test files may be created (existing tests are read-only, so pass_to_pass stays meaningful).
"""

from __future__ import annotations

import re
from pathlib import Path

from pydantic import BaseModel, ValidationError

from .sandbox import Sandbox

DISPLAY_ROOT = "/repo"
VIEW_LIMIT = 30000

TOOLS = [
    {"type": "text_editor_20250728", "name": "str_replace_based_edit_tool", "max_characters": VIEW_LIMIT},
    {
        "name": "run_tests",
        "description": (
            "Run pytest inside the task's Docker image against your current working tree (network disabled, "
            "repository mounted at /app). Pass pytest arguments as a list, e.g. "
            "[\"tests/test_my_feature.py\", \"-q\"] or [\"tests\", \"-q\", \"-x\"] for the whole suite (a few seconds). "
            "Returns the exit code and the last 150 lines of output."
        ),
        "input_schema": {
            "type": "object",
            "properties": {"args": {"type": "array", "items": {"type": "string"}, "description": "pytest arguments"}},
            "required": ["args"],
            "additionalProperties": False,
        },
        "eager_input_streaming": True,
    },
    {
        "name": "search_code",
        "description": (
            "Search the repository with a Python regular expression. Returns up to 80 matches as "
            "path:line: text. `path` limits the search to a file or directory (default: the whole repository)."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "pattern": {"type": "string", "description": "Python regex"},
                "path": {"type": "string", "description": "file or directory, e.g. src/click or /repo/tests"},
            },
            "required": ["pattern"],
            "additionalProperties": False,
        },
        "eager_input_streaming": True,
    },
]


class RunTestsInput(BaseModel):
    args: list[str]


class SearchInput(BaseModel):
    pattern: str
    path: str | None = None


class Workspace:
    def __init__(self, root: Path, source_dirs: list[str], test_dir: str, sandbox: Sandbox):
        self.root = root.resolve()
        self.source_dirs = source_dirs
        self.test_dir = test_dir
        self.sandbox = sandbox
        self.created_tests: set[str] = set()
        self.test_runs = 0

    # -------------------------------------------------------------- paths
    def _resolve(self, raw: str) -> tuple[Path, str]:
        p = raw.strip()
        if p == DISPLAY_ROOT or p.startswith(DISPLAY_ROOT + "/"):
            p = p[len(DISPLAY_ROOT):].lstrip("/")
        elif p.startswith("/"):
            raise ValueError(f"Path {raw!r} is outside the repository; use paths under {DISPLAY_ROOT}/")
        full = (self.root / p).resolve()
        if not full.is_relative_to(self.root):
            raise ValueError(f"Path {raw!r} escapes the repository")
        rel = full.relative_to(self.root).as_posix()
        return full, ("" if rel == "." else rel)

    def _check_writable(self, rel: str, exists: bool) -> None:
        if any(rel == d or rel.startswith(d.rstrip("/") + "/") for d in self.source_dirs):
            return
        if rel.startswith(self.test_dir + "/"):
            name = rel.rsplit("/", 1)[-1]
            if rel in self.created_tests:
                return
            if not exists and name.startswith("test_") and name.endswith(".py") and rel.count("/") == 1:
                return
            raise ValueError(
                f"{rel}: existing test files are read-only. Put new tests in a NEW file "
                f"{self.test_dir}/test_<feature>.py")
        raise ValueError(f"{rel}: only files under {', '.join(self.source_dirs)} and new test files may be changed")

    # --------------------------------------------------------- text editor
    def editor(self, inp: dict) -> tuple[str, bool]:
        cmd = inp.get("command")
        try:
            full, rel = self._resolve(str(inp.get("path", "")))
            if cmd == "view":
                return self._view(full, rel, inp.get("view_range")), False
            if cmd == "create":
                exists = full.exists()
                self._check_writable(rel, exists)
                text = inp.get("file_text")
                if not isinstance(text, str):
                    return "create needs file_text", True
                full.parent.mkdir(parents=True, exist_ok=True)
                full.write_text(text)
                if rel.startswith(self.test_dir + "/"):
                    self.created_tests.add(rel)
                return f"{'Overwrote' if exists else 'Created'} {DISPLAY_ROOT}/{rel}", False
            if cmd == "str_replace":
                self._check_writable(rel, full.exists())
                old, new = inp.get("old_str"), inp.get("new_str", "")
                if not isinstance(old, str) or not full.is_file():
                    return "str_replace needs an existing file and old_str", True
                text = full.read_text()
                count = text.count(old)
                if count != 1:
                    return f"old_str found {count} times in {rel}; it must match exactly once", True
                full.write_text(text.replace(old, new if isinstance(new, str) else "", 1))
                return f"Edited {DISPLAY_ROOT}/{rel}", False
            if cmd == "insert":
                self._check_writable(rel, full.exists())
                line = int(inp.get("insert_line", 0))
                text = inp.get("insert_text", "")
                rows = full.read_text().splitlines(keepends=True)
                if not 0 <= line <= len(rows):
                    return f"insert_line must be between 0 and {len(rows)}", True
                if text and not text.endswith("\n"):
                    text += "\n"
                rows.insert(line, text)
                full.write_text("".join(rows))
                return f"Inserted at line {line} of {DISPLAY_ROOT}/{rel}", False
            return f"Unsupported command {cmd!r} (use view, create, str_replace or insert)", True
        except (ValueError, OSError, UnicodeDecodeError) as exc:
            return str(exc), True

    def _view(self, full: Path, rel: str, view_range) -> str:
        if full.is_dir():
            rows = []
            for p in sorted(full.rglob("*")):
                r = p.relative_to(full)
                if any(part.startswith(".") or part == "__pycache__" for part in r.parts) or len(r.parts) > 2:
                    continue
                rows.append(f"{DISPLAY_ROOT}/{(Path(rel) / r).as_posix() if rel else r.as_posix()}{'/' if p.is_dir() else ''}")
            return "\n".join(rows) or "(empty directory)"
        if not full.exists():
            raise ValueError(f"{DISPLAY_ROOT}/{rel} does not exist")
        lines = full.read_text().splitlines()
        start, end = 1, len(lines)
        if isinstance(view_range, list) and len(view_range) == 2:
            start = max(1, int(view_range[0]))
            end = len(lines) if int(view_range[1]) == -1 else min(len(lines), int(view_range[1]))
        out = "\n".join(f"{n:6}\t{lines[n - 1]}" for n in range(start, end + 1))
        if len(out) > VIEW_LIMIT:
            out = out[:VIEW_LIMIT] + "\n... (truncated; use view_range to see the rest)"
        return out

    # ------------------------------------------------------------ run_tests
    def run_tests(self, inp: dict) -> tuple[str, bool]:
        try:
            args = RunTestsInput.model_validate(inp).args
        except ValidationError as exc:
            return f"Invalid input: {exc}", True
        if len(args) > 40:
            return "Too many arguments", True
        args = [a.replace(DISPLAY_ROOT + "/", "") for a in args]
        self.test_runs += 1
        code, output = self.sandbox.pytest_in_worktree(self.root, args)
        return f"exit code {code}\n{output}", False

    # ---------------------------------------------------------- search_code
    def search(self, inp: dict) -> tuple[str, bool]:
        try:
            q = SearchInput.model_validate(inp)
            rx = re.compile(q.pattern)
            base, _ = self._resolve(q.path or DISPLAY_ROOT)
        except (ValidationError, re.error, ValueError) as exc:
            return f"Invalid search: {exc}", True
        files = [base] if base.is_file() else sorted(
            p for p in base.rglob("*")
            if p.is_file() and p.suffix in {".py", ".md", ".rst", ".txt", ".toml", ".cfg"}
            and not any(part.startswith(".") or part == "__pycache__" for part in p.relative_to(self.root).parts)
        )
        hits = []
        for f in files:
            try:
                for n, line in enumerate(f.read_text().splitlines(), 1):
                    if rx.search(line):
                        hits.append(f"{f.relative_to(self.root).as_posix()}:{n}: {line.strip()[:200]}")
                        if len(hits) >= 80:
                            return "\n".join(hits) + "\n... (more matches; narrow the search)", False
            except UnicodeDecodeError:
                continue
        return "\n".join(hits) or "No matches", False

    def handlers(self) -> dict:
        return {
            "str_replace_based_edit_tool": self.editor,
            "run_tests": self.run_tests,
            "search_code": self.search,
        }
