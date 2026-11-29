"""A change that deletes or renames a file also changes the context pages that name it."""

from __future__ import annotations

from pathlib import Path

import check_context_coupling as coupling
import pytest

from tests.unit._harness_support import build_harness_repo, git


def _write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


@pytest.fixture()
def base(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A repository whose ``origin/main`` holds context pages that name files."""
    monkeypatch.delenv("ALPHA_GATE_BASE", raising=False)
    root = build_harness_repo(tmp_path / "repo")
    _write(root, "scripts/tool.py", "x = 1\n")
    _write(root, "scripts/unique_helper.py", "x = 1\n")
    _write(root, "a/__init__.py", "")
    _write(root, "b/__init__.py", "")
    _write(root, "docs/reference/guide.md", "Read [the tool](../../scripts/tool.py).\n")
    _write(root, "scripts/CONTEXT.md", "| `scripts/tool.py` | the tool |\n")
    _write(root, "CONTEXT.md", "The helper is unique_helper.py. Packages: `__init__.py`.\n")
    _write(root, "docs/archive/old.md", "`scripts/tool.py` `unique_helper.py`\n")
    git(root, "add", "-A")
    git(root, "commit", "--quiet", "-m", "chore: pages")
    git(root, "update-ref", "refs/remotes/origin/main", "HEAD")
    monkeypatch.chdir(root)
    return root


def test_a_deletion_requires_every_page_that_names_the_path(
    base: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    git(base, "rm", "--quiet", "scripts/tool.py")
    git(base, "commit", "--quiet", "-m", "refactor: drop tool")
    assert coupling.main([]) == 1
    # Full path in a code span, and a relative link; never the out-of-scope archive.
    assert capsys.readouterr().out.splitlines() == [
        "docs/reference/guide.md names scripts/tool.py, which this change deletes: "
        "update docs/reference/guide.md in this change",
        "scripts/CONTEXT.md names scripts/tool.py, which this change deletes: "
        "update scripts/CONTEXT.md in this change",
    ]


def test_changing_the_pages_in_the_same_change_passes(base: Path) -> None:
    (base / "scripts/tool.py").unlink()  # the working tree counts, nothing committed
    _write(base, "docs/reference/guide.md", "No tool.\n")
    (base / "scripts/CONTEXT.md").unlink()
    assert coupling.problems(base) == []


def test_a_rename_names_the_new_path(base: Path) -> None:
    git(base, "mv", "scripts/tool.py", "scripts/renamed_tool.py")
    lines = coupling.problems(base, "origin/main")
    assert lines[0] == (
        "docs/reference/guide.md names scripts/tool.py, which this change renames to "
        "scripts/renamed_tool.py: update docs/reference/guide.md in this change"
    )
    assert len(lines) == 2


def test_a_bare_file_name_counts_only_when_no_other_file_has_it(base: Path) -> None:
    (base / "scripts/unique_helper.py").unlink()
    (base / "a/__init__.py").unlink()
    assert coupling.problems(base) == [
        "CONTEXT.md names scripts/unique_helper.py, which this change deletes: "
        "update CONTEXT.md in this change"
    ]


def test_an_edit_never_requires_a_page_edit(base: Path) -> None:
    _write(base, "scripts/tool.py", "x = 2\n")
    _write(base, "scripts/new.py", "y = 1\n")
    assert coupling.problems(base) == []


def test_no_comparison_base_fails_loud(base: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert coupling.main(["--base", "no-such-ref"]) == 2
    assert "no comparison base: no-such-ref" in capsys.readouterr().out


def test_names_matches_whole_paths_only() -> None:
    page = "docs/reference/guide.md"
    assert coupling.names(page, "`scripts/tool.py`.", "scripts/tool.py", False)
    assert not coupling.names(page, "`scripts/tool.pyc`", "scripts/tool.py", False)
    assert not coupling.names(page, "`other/scripts/tool.py`", "scripts/tool.py", False)
    assert not coupling.names(page, "`tool.py`", "scripts/tool.py", False)
    assert coupling.names(page, "`tool.py`", "scripts/tool.py", True)
    assert coupling.names(page, "[x](../../scripts/tool.py#top)", "scripts/tool.py", False)
