"""A page's generated Code map block must equal ``fs.py map WORKSPACE --block`` output.

The block between ``<!-- generated: fs.py map WORKSPACE --block -->`` and ``<!-- end generated -->``
is the one stored copy of a derived list a page may hold
(docs/reference/invariants/documentation.md, Document lifecycle). This test regenerates every marked
block in the tracked Markdown and fails when a page differs, so the list cannot go stale.
"""

from __future__ import annotations

import re
import subprocess

import fs_map

from tests.unit._harness_support import REPO_ROOT as ROOT

START = re.compile(r"^<!-- generated: fs\.py map (\S+) --block -->$", re.MULTILINE)
PILOT_PAGES = (
    "docs/reference/invariants/backtest.md",
    "docs/reference/invariants/core.md",
    "docs/reference/invariants/forecast.md",
)


def _tracked_markdown() -> list[str]:
    listed = subprocess.run(
        ["git", "ls-files", "-z", "--", "*.md"], cwd=ROOT, check=True, capture_output=True
    )
    return [name for name in listed.stdout.decode("utf-8").split("\0") if name]


def _blocks(text: str) -> list[tuple[str, str]]:
    """(workspace, stored block with both markers) for each start marker; fails on a missing end."""
    found: list[tuple[str, str]] = []
    for match in START.finditer(text):
        end = text.find(fs_map.BLOCK_END, match.start())
        assert end != -1, f"generated block for {match.group(1)} has no {fs_map.BLOCK_END!r}"
        found.append((match.group(1), text[match.start() : end + len(fs_map.BLOCK_END)]))
    return found


def test_every_generated_code_map_block_equals_the_code() -> None:
    stale: list[str] = []
    for name in _tracked_markdown():
        for workspace, stored in _blocks((ROOT / name).read_text(encoding="utf-8")):
            if stored != fs_map.code_block(ROOT, workspace):
                stale.append(f"{name} ({workspace})")
    assert stale == [], (
        f"stale generated Code map blocks: {stale}. Replace each block with the output of "
        "`uv run python scripts/fs.py map WORKSPACE --block`."
    )


def test_pilot_pages_hold_one_generated_block() -> None:
    for name in PILOT_PAGES:
        blocks = _blocks((ROOT / name).read_text(encoding="utf-8"))
        assert len(blocks) == 1, f"{name} must hold one generated Code map block"


def test_a_changed_block_is_detected() -> None:
    stored = fs_map.code_block(ROOT, "packages/alpha-backtest")
    page = f"# Page\n\n{stored.replace('feed.py', 'gone.py')}\n"
    [(workspace, block)] = _blocks(page)
    assert workspace == "packages/alpha-backtest"
    assert block != fs_map.code_block(ROOT, workspace)
