"""The source-file helper lists tracked and unignored files only, and fails loud outside git."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from tests.unit._product_sources import product_python_files


def _write(root: Path, rel: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("x = 1\n", encoding="utf-8")


def test_lists_tracked_and_unignored_files_only(tmp_path: Path) -> None:
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    (tmp_path / ".gitignore").write_text(".venv-x/\n.venv-rule-qualified/\n", encoding="utf-8")
    _write(tmp_path, "src/a.py")
    subprocess.run(["git", "add", "src/a.py"], cwd=tmp_path, check=True)
    _write(tmp_path, "src/b.py")
    _write(tmp_path, ".venv-x/lib/c.py")
    _write(tmp_path, "workers/w/.venv-rule-qualified/d.py")
    found = product_python_files(tmp_path, ":(glob)**/*.py")
    assert found == [tmp_path / "src/a.py", tmp_path / "src/b.py"]


def test_default_roots_cover_packages_apps_and_workers(tmp_path: Path) -> None:
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    for rel in ("packages/p/src/m.py", "apps/a/src/n.py", "workers/w/o.py", "docs/skip.py"):
        _write(tmp_path, rel)
    found = [p.relative_to(tmp_path).as_posix() for p in product_python_files(tmp_path)]
    assert found == ["apps/a/src/n.py", "packages/p/src/m.py", "workers/w/o.py"]


def test_outside_git_raises_instead_of_returning_empty(tmp_path: Path) -> None:
    _write(tmp_path, "src/a.py")
    with pytest.raises(RuntimeError, match="not a usable git folder"):
        product_python_files(tmp_path, ":(glob)**/*.py")
