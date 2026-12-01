"""Importable helpers shared by the Claude Code harness test suite.

conftest.py fixtures aren't importable, so the plain-function/constant half of
the shared harness test scaffolding lives here instead; conftest.py's
`harness_repo` fixture builds on top of `git`.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def build_harness_repo(root: Path) -> Path:
    """Seed the disposable repository copied by harness tests."""
    root.mkdir()
    git(root, "-c", "maintenance.auto=false", "init", "--quiet")
    # Detached maintenance can remove Git files while the session template is copied.
    git(root, "config", "--local", "maintenance.auto", "false")
    git(root, "config", "user.email", "test@example.com")
    git(root, "config", "user.name", "Test")
    (root / ".gitignore").write_text(".claude/state/\n.alpha/state/\n")
    (root / "tracked.py").write_text("x = 1\n")
    (root / "README.md").write_text("# Fixture\n\nHarness test repository.\n")
    git(root, "add", "-A")
    git(root, "commit", "--quiet", "-m", "chore: init")
    git(root, "update-ref", "refs/remotes/origin/main", "HEAD")
    return root


def git(cwd: Path, *args: str, check: bool = True) -> str:
    result = subprocess.run(
        ["git", "-C", str(cwd), *args],
        capture_output=True,
        text=True,
        check=check,
    )
    return result.stdout.strip()
