"""Acting pages hold current truth only: no 2026-or-later date outside a link to the decision log.

Scope: every component page, the overview and every CONTEXT.md. A yyyy-mm-dd of 2026 or later
outside a Markdown link target fails, front matter included. Earlier dates are data facts (the
reserved cut-off, a model's pretraining cutoff) and pass. WAITING names the pages a later order
still rewrites; it may only shrink.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PROJECT = ROOT / "docs/reference/project"
WAITING = (
    "docs/reference/project/components/literature-worker.md",
    "docs/reference/project/components/research-cases-and-approval.md",
    "docs/reference/project/overview.md",
)
_LINK_TARGET = re.compile(r"\]\([^)]*\)")
_REF_TARGET = re.compile(r"^\[[^\]]+\]:.*$", re.M)
_RECENT_DATE = re.compile(r"\b20(?:2[6-9]|[3-9]\d)-\d{2}-\d{2}\b")


def _acting_pages() -> list[str]:
    tracked = subprocess.run(
        ["git", "ls-files", "*CONTEXT.md"], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout.split()
    contexts = [p for p in tracked if Path(p).name == "CONTEXT.md"]
    components = [p.relative_to(ROOT).as_posix() for p in (PROJECT / "components").glob("*.md")]
    return sorted({*components, "docs/reference/project/overview.md", *contexts})


def _dated_lines(page: str) -> list[str]:
    text = (ROOT / page).read_text("utf-8")
    text = _REF_TARGET.sub("", _LINK_TARGET.sub("]()", text))
    return [line for line in text.splitlines() if _RECENT_DATE.search(line)]


@pytest.mark.parametrize("page", [p for p in _acting_pages() if p not in WAITING])
def test_acting_page_holds_no_dated_history(page: str) -> None:
    dated = _dated_lines(page)
    assert not dated, f"{page}: a 2026-or-later date outside a link target: {dated}"


def test_waiting_pages_still_wait() -> None:
    """A page leaves WAITING when an order rewrites it date-free; the tuple may only shrink."""
    pages = set(_acting_pages())
    for page in WAITING:
        assert page in pages, f"{page} is gone: take it out of WAITING"
        assert _dated_lines(page), f"{page} is date-free now: take it out of WAITING"


def test_the_date_rule_reads_link_targets_and_front_matter() -> None:
    sample = "---\nreviewed: 2026-11-28\n---\nSee [log](decisions.md#2026-11-14-x), 2023-12-31."
    text = _REF_TARGET.sub("", _LINK_TARGET.sub("]()", sample))
    assert [line for line in text.splitlines() if _RECENT_DATE.search(line)] == [
        "reviewed: 2026-11-28"
    ]
