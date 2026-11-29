"""Component pages that hold current truth only: no dated history, decisions live in the log.

In each page named here, the "Decisions and open questions" section holds one
"Decisions: [by topic](../decisions-by-topic.md#<topic>)" line and undated "Open:" bullets, and no
2026-or-later yyyy-mm-dd appears outside a link target anywhere on the page. Earlier dates are data
facts (the reserved cut-off, a model's pretraining cutoff) and may stay.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
COMPONENTS = ROOT / "docs/reference/project/components"
CURRENT_TRUTH_PAGES = (
    "afml-worker.md",
    "ai-assistants.md",
    "data-layer.md",
    "delivery-and-agent-tooling.md",
    "forecasting.md",
    "monte-carlo.md",
    "options-data.md",
    "paper-and-live.md",
    "qlib.md",
    "rd-agent.md",
    "setup-lab.md",
    "strategies-and-signals.md",
    "toolbox.md",
    "validation-and-evidence.md",
    "web-workstation.md",
)
SECTION = "## Decisions and open questions"
_LINK_TARGET = re.compile(r"\]\([^)]*\)")
_REF_TARGET = re.compile(r"^\[[^\]]+\]:.*$", re.M)
_RECENT_DATE = re.compile(r"\b20(?:2[6-9]|[3-9]\d)-\d{2}-\d{2}\b")
TOPIC_PAGE = "../decisions-by-topic.md"
_DECISIONS_LINE = re.compile(rf"^- Decisions: \[by topic\]\({re.escape(TOPIC_PAGE)}#[a-z0-9-]+\)")


def _decisions_bullets(text: str) -> list[str]:
    lines = text.split(f"\n{SECTION}\n", 1)[1].split("\n## ", 1)[0].splitlines()
    bullets: list[str] = []
    for line in lines:
        if line.startswith("- "):
            bullets.append(line)
        elif line.strip():
            assert bullets, f"text before the first bullet: {line!r}"
            bullets[-1] += " " + line.strip()
    return bullets


@pytest.mark.parametrize("name", CURRENT_TRUTH_PAGES)
def test_component_page_has_no_dated_history(name: str) -> None:
    text = _REF_TARGET.sub("", _LINK_TARGET.sub("]()", (COMPONENTS / name).read_text("utf-8")))
    dated = [line for line in text.splitlines() if _RECENT_DATE.search(line)]
    assert not dated, f"{name}: a dated line outside a link target: {dated}"


@pytest.mark.parametrize("name", CURRENT_TRUTH_PAGES)
def test_decisions_section_is_one_topic_link_and_open_items(name: str) -> None:
    bullets = _decisions_bullets((COMPONENTS / name).read_text("utf-8"))
    assert bullets and _DECISIONS_LINE.match(bullets[0]), (
        f"{name}: the section starts with '- Decisions: [by topic]({TOPIC_PAGE}#<topic>)'"
    )
    others = [b for b in bullets[1:] if not b.startswith("- Open: ")]
    assert not others, f"{name}: only 'Open:' bullets follow the Decisions line: {others}"


def test_decisions_topic_anchors_exist() -> None:
    topics = (ROOT / "docs/reference/project/decisions-by-topic.md").read_text("utf-8")
    anchors = {
        re.sub(r"[^a-z0-9 -]", "", h.lower()).replace(" ", "-")
        for h in re.findall(r"^## (.+)$", topics, re.M)
    }
    for name in CURRENT_TRUTH_PAGES:
        first = _decisions_bullets((COMPONENTS / name).read_text("utf-8"))[0]
        anchor = first.split("decisions-by-topic.md#", 1)[1].split(")", 1)[0]
        assert anchor in anchors, f"{name}: no topic '#{anchor}' in decisions-by-topic.md"
