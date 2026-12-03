"""Capabilities the owner decided to remove carry the state "Being removed"; the status page lists
them first, and every page and Read first row that points at them says so."""

from __future__ import annotations

import os
import re
from pathlib import Path

import capabilities
import status

ROOT = Path(__file__).parents[2]
STATE = "Being removed"
HEADING = "## Being removed: do not build on"
_LINK = re.compile(r"\]\(([^)\s]+)\)")


def _being_removed() -> list[capabilities.Capability]:
    cmap = capabilities.load(ROOT)
    caps = [c for c in cmap.capabilities if c.state == STATE]
    assert caps, "no capability carries the state 'Being removed'"
    return caps


def _removed_pages() -> set[Path]:
    return {(ROOT / doc).resolve() for cap in _being_removed() for doc in cap.docs}


def _context_files(root: Path) -> list[Path]:
    found: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [
            d
            for d in dirnames
            if not d.startswith(".") and d not in {"node_modules", "__pycache__"}
        ]
        if "CONTEXT.md" in filenames:
            found.append(Path(dirpath) / "CONTEXT.md")
    return found


def _body_first_line(text: str) -> str:
    if text.startswith("---\n"):
        end = text.find("\n---", 4)
        if end != -1:
            text = text[end + 4 :]
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        return stripped
    return ""


def test_being_removed_is_a_capability_state() -> None:
    assert STATE in capabilities.STATES
    assert capabilities.main([]) == 0


def test_being_removed_capabilities_link_the_owner_decision() -> None:
    for cap in _being_removed():
        removal = getattr(cap, "removal", "")
        assert removal, cap.id
        assert "owner-decisions-6.md" in removal, cap.id


def test_status_page_lists_being_removed_first() -> None:
    text = status.render(ROOT)
    headings = [line for line in text.splitlines() if line.startswith("## ")]
    assert HEADING in headings
    assert headings.index(HEADING) < headings.index("## What works today")
    section = text.split(HEADING, 1)[1].split("\n## ", 1)[0]
    for cap in _being_removed():
        assert f"**{cap.label}**" in section, cap.id


def _unmarked_pages(pages: set[Path]) -> list[str]:
    unmarked = []
    for page in sorted(pages):
        assert page.is_file(), page
        first = _body_first_line(page.read_text(encoding="utf-8"))
        if not first.lstrip("*_> ").startswith(STATE):
            unmarked.append(f"{page}: {first!r}")
    return unmarked


def _unmarked_rows(root: Path, pages: set[Path]) -> list[str]:
    unmarked = []
    for ctx in _context_files(root):
        for line in ctx.read_text(encoding="utf-8").splitlines():
            if not line.startswith("|"):
                continue
            cells = line.split("|")
            if len(cells) < 3:
                continue
            read = cells[1]
            for link in _LINK.findall(read):
                target = link.split("#", 1)[0]
                if not target or "://" in target:
                    continue
                if (ctx.parent / target).resolve() in pages and "(being removed)" not in read:
                    unmarked.append(f"{ctx.relative_to(root)}: {line}")
    return unmarked


def test_every_being_removed_page_starts_with_the_marker() -> None:
    assert not _unmarked_pages(_removed_pages())


def test_read_first_rows_linking_a_being_removed_page_are_marked() -> None:
    assert not _unmarked_rows(ROOT, _removed_pages())


def test_an_unmarked_page_and_row_are_caught(tmp_path: Path) -> None:
    page = tmp_path.resolve() / "old.md"
    context = tmp_path / "CONTEXT.md"
    page.write_text("---\nowner: x\n---\n# Old\n\nStill in use.\n", encoding="utf-8")
    context.write_text("| [old part](old.md#old) | — | never |\n", encoding="utf-8")
    assert len(_unmarked_pages({page})) == 1
    assert len(_unmarked_rows(tmp_path, {page})) == 1

    page.write_text("# Old\n\nBeing removed: do not build on.\n", encoding="utf-8")
    context.write_text("| [old part (being removed)](old.md) | — | never |\n", encoding="utf-8")
    assert not _unmarked_pages({page})
    assert not _unmarked_rows(tmp_path, {page})
