"""fs.py pack prints the nearest CONTEXT.md files and their always-row sections, within budgets."""

from __future__ import annotations

from pathlib import Path

import fs
import fs_pack
import pytest

from tests.unit.test_filesystem_contract import (
    ROOT,
    context_files,
    read_first_rows,
    section_bytes,
)

_RULES = "# Rules\n\n## Owner authority\nOnly the owner.\n### Detail\nmore\n\n## Other\nskip\n"
_SMALL = "# Small\nwhole file\n"


def _context(name: str, rows: str, pad: int = 0) -> str:
    return (
        f"# {name}\n\n## Purpose\nx{'y' * pad}\n\n## Read first\n\n"
        f"| Read | Section | When |\n|---|---|---|\n{rows}\n## How to change it\n- a\n\n"
        "## Outputs\n- b\n"
    )


def _row(link: str, section: str, when: str) -> str:
    return f"| [doc]({link}) | {section} | {when} |\n"


def _repo(tmp_path: Path) -> Path:
    files = {
        "CLAUDE.md": "# identity\n",
        "CONTEXT.md": _context("root", _row("CLAUDE.md", "—", "always")),
        "docs/rules.md": _RULES,
        "docs/small.md": _SMALL,
        "docs/CONTEXT.md": _context("docs", _row("small.md", "—", "always")),
        "tests/CONTEXT.md": _context("tests", _row("../docs/rules.md", "Other", "always")),
        "apps/cli/CONTEXT.md": _context(
            "cli",
            _row("../../docs/rules.md", "Owner authority", "always")
            + _row("../../docs/rules.md", "Owner authority", "always")
            + _row("../../docs/small.md", "—", "always")
            + _row("../../docs/rules.md", "Other", "a change to other things")
            + _row("../../CLAUDE.md", "—", "always"),
        ),
        "apps/cli/src/cli/spine/CONTEXT.md": _context(
            "spine", _row("../../../../../docs/small.md", "—", "always")
        ),
    }
    for rel, text in files.items():
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text(text, encoding="utf-8")
    return tmp_path


def _run(root: Path, *paths: str) -> int:
    return fs.main(["--root", str(root), "pack", *paths])


def _headers(out: str) -> list[str]:
    return [line for line in out.splitlines() if line.startswith(("pack:", "==="))]


def test_pack_prints_context_then_always_sections_once_and_lists_conditional_rows(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _repo(tmp_path)
    assert _run(root, "apps/cli/src/cli/new_module.py") == 0
    out = capsys.readouterr().out
    context = (root / "apps/cli/CONTEXT.md").read_bytes()
    section = "## Owner authority\nOnly the owner.\n### Detail\nmore\n\n"
    total = len(context) + len(section) + len(_SMALL)
    assert _headers(out) == [
        f"pack: 3 files, {len(context)} routing bytes, {total} total bytes",
        f"=== apps/cli/CONTEXT.md {len(context)}",
        f"=== docs/rules.md#owner-authority {len(section)}",
        f"=== docs/small.md {len(_SMALL)}",
        "=== not loaded",
    ]
    assert f"=== docs/rules.md#owner-authority {len(section)}\n{section}===" in out
    assert out.endswith("=== not loaded\ndocs/rules.md | Other | a change to other things\n")
    assert "# identity" not in out  # CLAUDE.md is never printed


def test_a_folder_note_comes_before_its_workspace_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _repo(tmp_path)
    assert _run(root, "apps/cli/src/cli/spine/new.py") == 0
    headers = _headers(capsys.readouterr().out)
    note, workspace = "apps/cli/src/cli/spine/CONTEXT.md", "apps/cli/CONTEXT.md"
    assert headers[1:3] == [
        f"=== {note} {(root / note).stat().st_size}",
        f"=== {workspace} {(root / workspace).stat().st_size}",
    ]
    assert sum(h.startswith("=== docs/small.md ") for h in headers) == 1


@pytest.mark.parametrize(
    ("paths", "contexts"),
    [
        (["tests/unit/test_new.py", "tests/x"], ["tests/CONTEXT.md"]),
        (["docs/new.md"], ["docs/CONTEXT.md"]),
        (["apps/cli/x.py", "tests/unit/test_x.py", "docs/x.md"], ["apps/cli/CONTEXT.md"]),
        (["tests/unit/test_x.py", "docs/x.md"], ["CONTEXT.md"]),
        (["pyproject.toml"], ["CONTEXT.md"]),
    ],
)
def test_tests_and_docs_count_only_when_every_path_is_inside(
    tmp_path: Path, paths: list[str], contexts: list[str]
) -> None:
    assert fs_pack.context_paths(_repo(tmp_path), paths) == contexts


def test_over_a_budget_exits_one_with_the_full_output_and_one_stderr_line(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _repo(tmp_path)
    (root / "apps/big/CONTEXT.md").parent.mkdir(parents=True)
    (root / "apps/big/CONTEXT.md").write_text(_context("big", "", pad=12_400), encoding="utf-8")
    assert _run(root, "apps/big/x.py", "apps/cli/x.py") == 1
    captured = capsys.readouterr()
    routing = (root / "apps/big/CONTEXT.md").stat().st_size + (
        root / "apps/cli/CONTEXT.md"
    ).stat().st_size
    assert captured.err == f"over budget: routing {routing} of 12288\n"
    assert captured.out.endswith("docs/rules.md | Other | a change to other things\n")

    (root / "docs/small.md").write_text("# Small\n" + "z" * 20_500 + "\n", encoding="utf-8")
    assert _run(root, "apps/cli/x.py") == 1
    err = capsys.readouterr().err
    assert err.startswith("over budget: total ") and err.endswith(" of 20480\n")
    assert "routing" not in err


@pytest.mark.parametrize(
    ("paths", "rows"),
    [
        (["../outside.py"], None),
        (["apps/cli/x.py"], _row("../../docs/rules.md", "No such heading", "always")),
        (["apps/cli/x.py"], _row("../../docs/gone.md", "—", "sometimes")),
    ],
)
def test_usage_errors_exit_two(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], paths: list[str], rows: str | None
) -> None:
    root = _repo(tmp_path / "repo")
    if rows is not None:
        (root / "apps/cli/CONTEXT.md").write_text(_context("cli", rows), encoding="utf-8")
    assert _run(root, *paths) == 2
    assert capsys.readouterr().err.startswith("fs pack: ")


def test_no_path_is_a_usage_error(tmp_path: Path) -> None:
    with pytest.raises(SystemExit) as stop:
        _run(_repo(tmp_path))
    assert stop.value.code == 2


def test_the_parser_and_byte_counter_agree_with_the_contract_on_every_context_file() -> None:
    for rel in context_files():
        theirs = read_first_rows(rel)
        ours = fs_pack.read_first_rows(ROOT, rel)
        assert [(r.read, r.target, r.section, r.when) for r in ours] == [
            (r.read, r.target, r.section, r.when) for r in theirs
        ], rel
        for row in theirs:
            if row.target is None or row.section == fs_pack.NONE_MARK:
                continue
            text = fs_pack.section_text(ROOT / row.target, row.section)
            size = None if text is None else len(text.encode("utf-8"))
            assert size == section_bytes(ROOT / row.target, row.section), (rel, row)
