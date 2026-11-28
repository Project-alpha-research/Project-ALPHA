"""No current page tells the reader to run `alpha research`.

The owner retired the research-case machinery on 2026-11-23 (owner-decisions-6.md). A current
Markdown page may still name `alpha research`, but only in a block that says the group is
retired; it points at the command that replaced it instead. History keeps the old command:
ADRs, the archive, the dated owner-decision pages, and the protected research protocols that
have no owner yes for an edit yet.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).parents[2]

HISTORY = (
    "docs/adr/",
    "docs/archive/",
    ".agents/skills/alpha-research-protocols/",
)
_OWNER_DECISIONS = re.compile(r"^docs/reference/project/owner-decisions(-\d+)?\.md$")
_COMMAND = re.compile(r"\balpha research\b")
_BLOCK_START = re.compile(r"^\s*(?:[-*+]|\d+\.)\s|^\s*\|")


def _current_pages() -> list[str]:
    out = subprocess.run(
        ["git", "-C", str(ROOT), "ls-files", "-z", "--", "*.md"],
        check=True,
        capture_output=True,
    ).stdout.decode("utf-8")
    return sorted(
        rel
        for rel in out.split("\0")
        if rel
        and not rel.startswith(HISTORY)
        and not _OWNER_DECISIONS.match(rel)
        and (ROOT / rel).is_file()
    )


def _blocks(text: str) -> list[str]:
    """Paragraphs, with each list item and table row as a block of its own."""
    blocks: list[list[str]] = []
    current: list[str] = []
    for line in text.splitlines():
        if not line.strip() or _BLOCK_START.match(line):
            if current:
                blocks.append(current)
            current = [line] if line.strip() else []
        else:
            current.append(line)
    if current:
        blocks.append(current)
    return ["\n".join(block) for block in blocks]


def _unretired_mentions(text: str) -> list[str]:
    return [
        block.strip().splitlines()[0][:100]
        for block in _blocks(text)
        if _COMMAND.search(block) and "retired" not in block.casefold()
    ]


def test_blocks_split_paragraphs_list_items_and_table_rows() -> None:
    text = "One\ntwo\n\n- item `alpha research capture`\n  goes on\n- retired item\n| a |\n| b |\n"
    assert _blocks(text) == [
        "One\ntwo",
        "- item `alpha research capture`\n  goes on",
        "- retired item",
        "| a |",
        "| b |",
    ]
    assert _unretired_mentions(text) == ["- item `alpha research capture`"]
    assert _unretired_mentions("The retired `alpha research capture` stays named.") == []
    assert _unretired_mentions("`alpha-research-protocols` and `alpha_research`") == []


def test_no_current_page_tells_the_reader_to_run_alpha_research() -> None:
    pages = _current_pages()
    assert "README.md" in pages
    assert not any(_OWNER_DECISIONS.match(rel) for rel in pages)
    problems = [
        f"{rel}: {first}"
        for rel in pages
        for first in _unretired_mentions((ROOT / rel).read_text(encoding="utf-8"))
    ]
    assert not problems, (
        "A current page names `alpha research` without saying the group is retired. Point at "
        "the command that replaced it (`alpha idea new`, `alpha test`, `alpha library`, "
        "`alpha confirm`) or say the group is retired:\n" + "\n".join(problems)
    )
