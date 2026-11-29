"""Hold each ``docs/reference`` page to a byte budget an agent can load whole.

A tracked ``docs/reference/**/*.md`` page may hold at most 8,192 bytes. Two dated logs are exempt
by owner decision: the owner-decision log volumes and the file-system measurement log. Pages over
the budget today are capped at their size in ``docs/reference/page-size-baseline.json``, which only
shrinks: a page may not grow past its entry, an entry for a page back within the budget (or gone)
must leave, and compared with the baseline on ``origin/main`` no entry may be added or raised.
The rule: docs/reference/invariants/documentation.md (Caps are split triggers).
"""

import json
import subprocess
from fnmatch import fnmatchcase
from functools import cache
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[2]
REFERENCE_DIR = "docs/reference"
BASELINE_REL = "docs/reference/page-size-baseline.json"
BASELINE = ROOT / BASELINE_REL
MAIN_REF = "origin/main"
BUDGET = 8_192
EXEMPT = (
    "docs/reference/project/owner-decisions*.md",  # the append-only decision log
    "docs/reference/project/file-system-measurement.md",  # the dated measurement log
)
ADVICE = (
    "split the page by heading into a sibling file and route the sibling from "
    "docs/reference/invariants/README.md"
)


def _git(*args: str) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(["git", *args], cwd=ROOT, check=False, capture_output=True)


def is_exempt(name: str) -> bool:
    return any(fnmatchcase(name, pattern) for pattern in EXEMPT)


@cache
def measure_pages() -> dict[str, int]:
    """Byte size of every tracked, non-exempt Markdown page under docs/reference."""
    listed = _git("ls-files", "-z", "--", REFERENCE_DIR)
    assert listed.returncode == 0, listed.stderr.decode(errors="replace")
    names = [name for name in listed.stdout.decode("utf-8").split("\0") if name.endswith(".md")]
    assert names, f"{REFERENCE_DIR} has no tracked Markdown pages"
    return {name: (ROOT / name).stat().st_size for name in names if not is_exempt(name)}


def parse_baseline(text: str | bytes) -> dict[str, int]:
    """The baseline, failing loud unless it maps page paths to positive whole byte counts."""
    data = json.loads(text)
    assert isinstance(data, dict), f"{BASELINE_REL} must be a map of page paths to byte sizes"
    bad = [
        name
        for name, size in data.items()
        if not name.startswith(f"{REFERENCE_DIR}/") or type(size) is not int or size < 1
    ]
    assert not bad, f"{BASELINE_REL}: entries need docs/reference paths and positive sizes: {bad}"
    return data


@cache
def read_baseline() -> dict[str, int]:
    return parse_baseline(BASELINE.read_text(encoding="utf-8"))


def budget_problems(measured: dict[str, int], recorded: dict[str, int]) -> list[str]:
    """Pages over the budget off the baseline, pages past their entry, and stale entries."""
    errors = []
    for name, size in sorted(measured.items()):
        if size <= BUDGET:
            continue
        if name not in recorded:
            errors.append(f"{name} ({size:,} bytes) is over the {BUDGET:,}-byte budget: {ADVICE}")
        elif size > recorded[name]:
            errors.append(
                f"{name} ({size:,} bytes) grew past its baseline entry {recorded[name]:,}: {ADVICE}"
            )
    for name in sorted(recorded):
        if is_exempt(name):
            errors.append(f"{name}: exempt from the budget; remove it from {BASELINE_REL}")
        elif name not in measured:
            errors.append(f"{name}: no longer a tracked page; remove it from {BASELINE_REL}")
        elif measured[name] <= BUDGET:
            errors.append(f"{name}: now within the budget; remove it from {BASELINE_REL}")
    return errors


def baseline_growth(previous: dict[str, int], current: dict[str, int]) -> list[str]:
    """Entries ``current`` adds to or raises above ``previous``."""
    errors = []
    for name, size in sorted(current.items()):
        if name not in previous:
            errors.append(f"{name}: added to {BASELINE_REL}; {ADVICE}")
        elif size > previous[name]:
            errors.append(f"{name}: raised from {previous[name]} to {size} in {BASELINE_REL}")
    return errors


def test_reference_pages_keep_the_byte_budget() -> None:
    errors = budget_problems(measure_pages(), read_baseline())
    assert not errors, "\n".join(errors)


def test_baseline_never_grows_against_main() -> None:
    """Editing the baseline to admit growth fails: no entry is added or raised since main."""
    base = _git("merge-base", "HEAD", MAIN_REF)
    assert base.returncode == 0, (
        f"cannot find the merge base with {MAIN_REF} (run `git fetch origin`): "
        + base.stderr.decode(errors="replace")
    )
    commit = base.stdout.decode().strip()
    listed = _git("ls-tree", commit, "--", BASELINE_REL)
    assert listed.returncode == 0, listed.stderr.decode(errors="replace")
    if not listed.stdout.strip():
        return  # main has no baseline yet: this change introduces it
    shown = _git("show", f"{commit}:{BASELINE_REL}")
    assert shown.returncode == 0, shown.stderr.decode(errors="replace")
    errors = baseline_growth(parse_baseline(shown.stdout), read_baseline())
    assert not errors, "\n".join(errors)


def test_exempt_names_only_the_two_dated_logs() -> None:
    assert is_exempt("docs/reference/project/owner-decisions.md")
    assert is_exempt("docs/reference/project/owner-decisions-5.md")
    assert is_exempt("docs/reference/project/file-system-measurement.md")
    assert not is_exempt("docs/reference/project/decisions-by-topic.md")
    assert not is_exempt("docs/reference/invariants/owner-decisions.md")


def test_budget_problems_name_each_failure() -> None:
    measured = {
        "docs/reference/new.md": BUDGET + 1,
        "docs/reference/grew.md": 9_500,
        "docs/reference/kept.md": 9_000,
        "docs/reference/shrank.md": BUDGET,
        "docs/reference/small.md": 100,
    }
    recorded = {
        "docs/reference/grew.md": 9_400,
        "docs/reference/kept.md": 9_100,
        "docs/reference/shrank.md": 9_000,
        "docs/reference/gone.md": 9_000,
        "docs/reference/project/owner-decisions-2.md": 11_000,
    }
    errors = budget_problems(measured, recorded)
    assert len(errors) == 5
    grew, new, gone, exempt, shrank = errors
    assert grew.startswith("docs/reference/grew.md (9,500 bytes) grew past")
    assert new.startswith("docs/reference/new.md (8,193 bytes) is over the 8,192-byte")
    assert grew.endswith(ADVICE) and new.endswith(ADVICE)
    assert (
        gone == f"docs/reference/gone.md: no longer a tracked page; remove it from {BASELINE_REL}"
    )
    assert exempt.startswith("docs/reference/project/owner-decisions-2.md: exempt")
    assert (
        shrank == f"docs/reference/shrank.md: now within the budget; remove it from {BASELINE_REL}"
    )


def test_baseline_growth_names_added_and_raised_entries() -> None:
    previous = {"docs/reference/a.md": 9_000}
    current = {"docs/reference/a.md": 9_100, "docs/reference/b.md": 8_200}
    assert baseline_growth(previous, current) == [
        f"docs/reference/a.md: raised from 9000 to 9100 in {BASELINE_REL}",
        f"docs/reference/b.md: added to {BASELINE_REL}; {ADVICE}",
    ]
    assert baseline_growth(current, {"docs/reference/a.md": 9_050}) == []


@pytest.mark.parametrize(
    "text",
    [
        '{"docs/reference/a.md": NaN}',
        '{"docs/reference/a.md": 9000.0}',
        '{"docs/reference/a.md": true}',
        '{"docs/reference/a.md": "9000"}',
        '{"docs/reference/a.md": 0}',
        '{"docs/other/a.md": 9000}',
        '["docs/reference/a.md"]',
    ],
)
def test_malformed_baseline_fails_loud(text: str) -> None:
    with pytest.raises(AssertionError):
        parse_baseline(text)
