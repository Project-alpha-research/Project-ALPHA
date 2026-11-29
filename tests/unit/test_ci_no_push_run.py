"""CI does not run the full suite again on a push to main.

The merge queue already ran the full root suite, and each job the change needs, on the commit that
lands, and the nightly workflow runs the whole suite on main again. A push run only repeated the
queue run and competed for runners.
"""

from pathlib import Path
from typing import Any

import yaml  # type: ignore[import-untyped]

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = ROOT / ".github" / "workflows"
FULL_SUITE = "gate.py component backend-tests"


def _load(name: str) -> dict[Any, Any]:
    loaded = yaml.safe_load((WORKFLOWS / name).read_text(encoding="utf-8"))
    assert isinstance(loaded, dict)
    return loaded


def test_ci_triggers_are_exactly_pull_request_and_merge_group() -> None:
    # PyYAML reads the workflow key `on` as the boolean True.
    triggers = _load("ci.yml")[True]
    assert set(triggers) == {"pull_request", "merge_group"}


def test_gate_base_does_not_fall_back_to_the_push_before_commit() -> None:
    base = str(_load("ci.yml")["env"]["ALPHA_GATE_BASE"])
    assert "github.event.before" not in base
    assert "github.event.merge_group.base_sha" in base


def test_the_merge_queue_still_runs_the_full_suite() -> None:
    tests = _load("ci.yml")["jobs"]["tests"]
    condition = str(tests["if"])
    # The only gate is "not a pull request", so a merge_group event runs every shard.
    assert condition.replace(" ", "") == "github.event_name!='pull_request'"
    assert tests["strategy"]["matrix"]["shard"] == [1, 2, 3, 4, 5, 6]


def test_ci_ok_always_runs_and_needs_the_suite_and_coverage() -> None:
    ci_ok = _load("ci.yml")["jobs"]["ci-ok"]
    assert ci_ok["if"] == "always()"
    assert {"tests", "coverage"} <= set(ci_ok["needs"])


def test_nightly_runs_the_whole_suite() -> None:
    jobs = _load("nightly.yml")["jobs"]
    runs = [str(step.get("run", "")) for job in jobs.values() for step in job.get("steps", [])]
    assert any(FULL_SUITE in run for run in runs)
