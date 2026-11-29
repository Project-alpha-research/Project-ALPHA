"""In the merge queue the worker and web jobs run only when their files changed.

The `changes` job picks them from the diff against the queue's base, as on a pull request; an
unknown base still selects every job (``gate_components.ci_changes``). The full root suite still
runs in the merge queue.
"""

from pathlib import Path
from typing import Any

import yaml  # type: ignore[import-untyped]

ROOT = Path(__file__).resolve().parents[2]
CI = ROOT / ".github" / "workflows" / "ci.yml"


def _jobs() -> dict[str, Any]:
    loaded = yaml.safe_load(CI.read_text(encoding="utf-8"))
    assert isinstance(loaded, dict)
    jobs = loaded["jobs"]
    assert isinstance(jobs, dict)
    return jobs


def _select_step() -> dict[str, Any]:
    steps = _jobs()["changes"]["steps"]
    matches = [step for step in steps if step.get("id") == "select"]
    assert len(matches) == 1, "the changes job needs exactly one step with id `select`"
    step = matches[0]
    assert isinstance(step, dict)
    return step


def test_changes_select_step_does_not_force_every_job_in_the_merge_queue() -> None:
    step = _select_step()
    assert "gate.py changes" in str(step["run"])
    assert "--all" not in str(step["run"])
    assert "--all" not in str(step.get("env", {}))


def test_frontend_job_is_decided_by_the_web_output_on_every_event() -> None:
    frontend = _jobs()["frontend"]
    condition = str(frontend["if"])
    assert "needs.changes.outputs.web == 'true'" in condition
    assert "event_name" not in condition
    assert "changes" in frontend["needs"]


def test_worker_jobs_are_decided_by_their_changes_output() -> None:
    jobs = _jobs()
    for job, output in (
        ("qlib-worker", "qlib"),
        ("literature-worker", "literature"),
        ("afml-worker", "afml"),
    ):
        condition = str(jobs[job]["if"])
        assert f"needs.changes.outputs.{output} == 'true'" in condition
        assert "event_name" not in condition


def test_the_merge_queue_still_runs_the_full_root_suite() -> None:
    jobs = _jobs()
    assert str(jobs["tests"]["if"]).replace(" ", "") == "github.event_name!='pull_request'"
    assert jobs["coverage"]["needs"] == "tests"
