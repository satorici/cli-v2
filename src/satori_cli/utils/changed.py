"""Changed-only local runs: which files changed in a git checkout, as playbook parameters.

A playbook opts in by reading ``${{CHANGED_FILES}}`` (the changed files, shell-quoted and
space-separated) and ``${{CHANGED_SINCE}}`` (the git ref they were compared against), with
defaults defined in the playbook that mean "everything" (e.g. ``CHANGED_FILES: [["."]]`` and
``CHANGED_SINCE: [[""]]``) so the same file keeps working on full runs and in CI.
"""

from __future__ import annotations

import fnmatch
import os
import shlex
import subprocess
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Literal

from ..exceptions import SatoriError

CHANGED_FILES = "CHANGED_FILES"
CHANGED_SINCE = "CHANGED_SINCE"
CHANGED_INPUTS = (CHANGED_FILES, CHANGED_SINCE)

# A change to any of these can affect every check (dependencies, tool configuration or the
# playbook itself), so it runs the whole playbook instead of a narrowed one.
GLOBAL_FILES = (
    "package.json",
    "package-lock.json",
    "pnpm-lock.yaml",
    "pnpm-workspace.yaml",
    "yarn.lock",
    "bun.lock",
    "bun.lockb",
    "pyproject.toml",
    "uv.lock",
    "poetry.lock",
    "requirements*.txt",
    "setup.py",
    "setup.cfg",
    "go.mod",
    "go.sum",
    "Cargo.toml",
    "Cargo.lock",
    "Gemfile",
    "Gemfile.lock",
    "tsconfig*.json",
    "vitest.config.*",
    "vite.config.*",
    "jest.config.*",
    "conftest.py",
    "pytest.ini",
    "tox.ini",
    "ruff.toml",
    ".ruff.toml",
    ".satori*.yml",
    ".satori*.yaml",
)


@dataclass
class ChangedScope:
    mode: Literal["changed", "full"]
    since: str
    files: list[str] = field(default_factory=list)
    reason: str | None = None

    def parameters(self) -> dict[str, list[str]]:
        """Parameters for a narrowed run; empty for a full one (the playbook defaults apply)."""
        if self.mode != "changed":
            return {}
        return {
            CHANGED_FILES: [" ".join(_quote(f) for f in self.files)],
            CHANGED_SINCE: [self.since],
        }

    def describe(self) -> str:
        if self.mode == "changed":
            n = len(self.files)
            return f"{n} changed file{'s' if n != 1 else ''} since {self.since}"
        return f"full ({self.reason})"


def _quote(path: str) -> str:
    # A leading "-" would be read as an option by the tool receiving the list.
    return shlex.quote(f"./{path}" if path.startswith("-") else path)


def _git(git: str, workdir: str, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [git, "-C", workdir, *args],
        check=False,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
    )


def global_file(path: str) -> bool:
    name = PurePosixPath(path).name
    return any(fnmatch.fnmatchcase(name, pattern) for pattern in GLOBAL_FILES)


def changed_scope(git: str, workdir: str, since: str = "HEAD") -> ChangedScope:
    """Files under ``workdir`` changed since ``since`` (committed after it, staged, unstaged
    and untracked; deleted files excluded), or a full scope with the reason when narrowing
    would be unsafe or pointless."""
    if _git(git, workdir, "rev-parse", "--is-inside-work-tree").returncode != 0:
        raise SatoriError(f"--changed needs a git checkout: {workdir} is not one.")
    if (
        _git(
            git, workdir, "rev-parse", "--verify", "--quiet", f"{since}^{{commit}}"
        ).returncode
        != 0
    ):
        raise SatoriError(f"--changed: unknown git ref {since!r}.")

    diff = _git(
        git,
        workdir,
        "diff",
        "-z",
        "--name-only",
        "--relative",
        "--diff-filter=ACMR",
        since,
        "--",
    )
    untracked = _git(git, workdir, "ls-files", "-z", "--others", "--exclude-standard")
    for result in (diff, untracked):
        if result.returncode != 0:
            raise SatoriError(f"git failed: {result.stderr.strip()[:500]}")

    seen: dict[str, None] = {}
    for name in (diff.stdout + untracked.stdout).split("\0"):
        if name and (Path(workdir) / name).is_file():
            seen.setdefault(name, None)
    files = list(seen)

    if not files:
        return ChangedScope("full", since, reason=f"no changes since {since}")
    if hits := [f for f in files if global_file(f)]:
        return ChangedScope("full", since, files, reason=f"{hits[0]} changed")
    return ChangedScope("changed", since, files)
