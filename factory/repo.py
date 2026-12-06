"""Git operations on the starting repository: clone, base commit, worktrees, diffs, upstream checks."""

from __future__ import annotations

import re
import shutil
import subprocess
import threading
from pathlib import Path

from .config import RepoConfig


class GitError(RuntimeError):
    pass


def git(cwd: Path, *args: str, check: bool = True, input: str | None = None) -> str:
    proc = subprocess.run(
        ["git", *args], cwd=cwd, input=input, capture_output=True, text=True,
        encoding="utf-8", errors="replace",
    )
    if check and proc.returncode != 0:
        raise GitError(f"git {' '.join(args)} failed in {cwd}:\n{proc.stderr.strip()}")
    return proc.stdout


_WORKTREE_LOCK = threading.Lock()


class Repo:
    """A full clone of the starting repository, pinned to one base commit."""

    def __init__(self, cfg: RepoConfig, work_dir: Path):
        self.cfg = cfg
        self.clone_dir = (work_dir / "repos" / cfg.name).resolve()
        self.commit = ""

    # ----------------------------------------------------------------- setup
    def ensure_clone(self) -> str:
        if not (self.clone_dir / ".git").exists():
            self.clone_dir.parent.mkdir(parents=True, exist_ok=True)
            git(self.clone_dir.parent, "clone", "--quiet", self.cfg.url, self.clone_dir.name)
        else:
            git(self.clone_dir, "fetch", "--quiet", "--tags", "origin")
        self.commit = git(self.clone_dir, "rev-parse", f"{self.cfg.ref}^{{commit}}").strip()
        if len(self.commit) != 40:
            raise GitError(f"could not resolve {self.cfg.ref} to a full commit hash")
        return self.commit

    @property
    def upstream(self) -> str:
        return f"origin/{self.cfg.upstream_branch}"

    def upstream_commit(self) -> str:
        return git(self.clone_dir, "rev-parse", self.upstream).strip()

    def commit_info(self) -> dict:
        out = git(self.clone_dir, "log", "-1", "--format=%H%n%cI%n%s", self.commit).splitlines()
        return {"commit": out[0], "date": out[1], "subject": out[2], "ref": self.cfg.ref}

    # ------------------------------------------------------------- worktrees
    def worktree(self, path: Path) -> Path:
        """A fresh, clean checkout of the base commit at `path`."""
        path = path.resolve()
        with _WORKTREE_LOCK:  # worktree add/remove touch the shared clone's metadata
            if path.exists():
                git(self.clone_dir, "worktree", "remove", "--force", str(path), check=False)
                shutil.rmtree(path, ignore_errors=True)
            git(self.clone_dir, "worktree", "prune")
            path.parent.mkdir(parents=True, exist_ok=True)
            git(self.clone_dir, "worktree", "add", "--quiet", "--detach", str(path), self.commit)
        return path

    def diff(self, worktree: Path, include: list[str] | None = None, exclude: list[str] | None = None) -> str:
        """Unified diff of the worktree against the base commit, new files included."""
        specs = list(include or ["."]) + [f":(exclude){p}" for p in (exclude or [])]
        git(worktree, "add", "-A")
        try:
            return git(worktree, "diff", "--cached", "--binary", self.commit, "--", *specs)
        finally:
            git(worktree, "reset", "-q")

    def changed_files(self, worktree: Path) -> list[tuple[str, str]]:
        git(worktree, "add", "-A")
        try:
            out = git(worktree, "diff", "--cached", "--name-status", self.commit)
        finally:
            git(worktree, "reset", "-q")
        rows = []
        for line in out.splitlines():
            status, _, name = line.partition("\t")
            rows.append((status[:1], name.split("\t")[-1]))
        return rows

    # -------------------------------------------------------- model context
    def files_at_base(self, prefix: str) -> list[str]:
        out = git(self.clone_dir, "ls-tree", "-r", "--name-only", self.commit, "--", prefix)
        return [p for p in out.splitlines() if p]

    def read_at_base(self, path: str) -> str:
        return git(self.clone_dir, "show", f"{self.commit}:{path}")

    def source_bundle(self) -> str:
        """Every library source file at the base commit, as one text block."""
        parts = []
        for d in self.cfg.source_dirs:
            for path in self.files_at_base(d):
                if path.endswith((".py", ".ts", ".js", ".cpp", ".h", ".hpp")):
                    parts.append(f"<file path=\"{path}\">\n{self.read_at_base(path)}</file>")
        return "\n\n".join(parts)

    def test_overview(self) -> str:
        """Test file listing plus the shared fixtures, so generated tests follow house style."""
        files = self.files_at_base(self.cfg.test_dir)
        listing = "\n".join(f"- {p}" for p in files if p.endswith(".py"))
        conftest = f"{self.cfg.test_dir}/conftest.py"
        extra = ""
        if conftest in files:
            extra = f"\n\n<file path=\"{conftest}\">\n{self.read_at_base(conftest)}</file>"
        for sample in self.style_tests():
            head = "\n".join(self.read_at_base(sample).splitlines()[:120])
            extra += f"\n\n<file path=\"{sample}\" lines=\"1-120\">\n{head}\n</file>"
        return f"Test files at the base commit:\n{listing}{extra}"

    def style_tests(self) -> list[str]:
        """Test files shown as house style: the configured ones, else the largest test module."""
        if self.cfg.style_tests:
            return self.cfg.style_tests
        out = git(self.clone_dir, "ls-tree", "-r", "-l", self.commit, "--", self.cfg.test_dir)
        sized = []
        for line in out.splitlines():
            meta, _, path = line.partition("\t")
            name = path.rsplit("/", 1)[-1]
            if name.startswith("test_") and name.endswith(".py"):
                sized.append((int(meta.split()[3]), path))
        return [max(sized)[1]] if sized else []

    def changelog_path(self) -> str:
        """The configured changelog, else CHANGES/CHANGELOG/HISTORY/NEWS(.md|.rst|.txt) at the root."""
        if self.cfg.changelog:
            return self.cfg.changelog
        names = git(self.clone_dir, "ls-tree", "--name-only", self.commit).splitlines()
        return next((n for n in names if re.fullmatch(r"(?i)(changes|changelog|history|news)(\.(md|rst|txt))?", n)), "")

    def changelog_head(self, lines: int = 160) -> str:
        path = self.changelog_path()
        return "\n".join(self.read_at_base(path).splitlines()[:lines]) if path else ""

    def docs_index(self) -> str:
        rows = []
        for d in self.cfg.docs:
            if d.endswith((".md", ".rst")):
                continue
            for path in self.files_at_base(d):
                if path.endswith((".md", ".rst")):
                    text = self.read_at_base(path).strip().splitlines()
                    title = next((t.strip("# ").strip() for t in text if t.strip() and not t.startswith((".", ":"))), "")
                    rows.append(f"- {path}: {title}")
        return "\n".join(rows)

    def upstream_summary(self) -> str:
        """What upstream changed after the base commit: features we must not re-propose."""
        log = git(self.clone_dir, "log", "--format=- %s", f"{self.commit}..{self.upstream}", check=False)
        changelog = self.changelog_path()
        changes = git(self.clone_dir, "diff", self.commit, self.upstream, "--", changelog, check=False) if changelog else ""
        docs = git(self.clone_dir, "diff", self.commit, self.upstream, "--", "docs", check=False)
        if len(docs) > 12000:
            docs = docs[:12000] + "\n... (truncated)"
        return (f"Commits on {self.upstream} after the base commit:\n{log or '(none)'}\n\n"
                f"{changelog or 'Changelog'} diff:\n{changes or '(none)'}\n\n"
                f"Documentation diff (includes the maintainers' statements of scope):\n{docs or '(none)'}")

    # ------------------------------------------------------- upstream check
    def symbol_status(self, symbol: str) -> dict:
        """Where an identifier appears: at the base commit and on the upstream branch.

        A symbol that is absent at base but present upstream means upstream has already
        added something by that name, so the feature probably exists upstream.
        """
        def hits(rev: str) -> list[str]:
            out = git(self.clone_dir, "grep", "-n", "-w", "-F", "-e", symbol, rev, "--",
                      *self.cfg.source_dirs, check=False)
            return out.splitlines()

        at_base, upstream = hits(self.commit), hits(self.upstream)
        return {
            "symbol": symbol,
            "at_base": len(at_base),
            "upstream": len(upstream),
            "added_upstream": not at_base and bool(upstream),
            "examples": upstream[:3],
        }
