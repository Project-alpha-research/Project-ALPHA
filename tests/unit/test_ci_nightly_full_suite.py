"""The scheduled nightly workflow runs the whole root test suite on main in one unsharded job."""

from pathlib import Path
from typing import Any

import yaml  # type: ignore[import-untyped]

ROOT = Path(__file__).resolve().parents[2]
NIGHTLY = ROOT / ".github" / "workflows" / "nightly.yml"
FULL_SUITE = "gate.py component backend-tests"


def _nightly() -> dict[Any, Any]:
    loaded = yaml.safe_load(NIGHTLY.read_text(encoding="utf-8"))
    assert isinstance(loaded, dict)
    return loaded


def _runs(job: dict[str, Any]) -> list[str]:
    return [str(step.get("run", "")) for step in job.get("steps", [])]


def test_nightly_runs_on_a_schedule() -> None:
    # PyYAML reads the workflow key `on` as the boolean True.
    triggers = _nightly()[True]
    assert triggers.get("schedule"), "nightly.yml has no schedule trigger"


def test_a_nightly_job_runs_the_whole_suite_unsharded_with_room_to_finish() -> None:
    jobs = _nightly()["jobs"]
    full = {
        name: job
        for name, job in jobs.items()
        if any(FULL_SUITE in run and "--shard" not in run for run in _runs(job))
    }
    assert full, "no nightly job runs 'gate.py component backend-tests' without --shard"
    for name, job in full.items():
        assert int(job["timeout-minutes"]) >= 120, name
        assert "if" not in job, f"{name} must run on every scheduled night"
