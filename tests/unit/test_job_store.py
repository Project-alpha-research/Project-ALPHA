"""The durable job journal: status and event order, bounded windows, cancellation, reconcile."""

from __future__ import annotations

import json
import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import cast

import pytest

from alpha_cli.home_db import DATABASE_NAME
from alpha_cli.job_rows import JobStatus
from alpha_cli.job_store import JobStore
from alpha_core import DataError

JOB_ID = "d5429915-8f7a-430b-b575-0667873179ab"
RUN_ID = "0123456789abcdef"
START = datetime(2026, 7, 19, 10, 0, tzinfo=UTC)


def test_job_status_and_event_journal_are_atomic_and_terminal(tmp_path: Path) -> None:
    store = JobStore(tmp_path)
    job = store.create_job(
        kind="validation_suite",
        request={"families": ["bootstrap", "student_t", "garch"]},
        job_id=JOB_ID,
        at=START,
    )
    assert job["status"] == "queued"
    assert job["last_sequence"] == 1

    running = store.set_job_status(JOB_ID, "running", at=START + timedelta(seconds=1))
    heartbeat = store.append_job_event(
        JOB_ID,
        event_type="heartbeat",
        payload={"progress": 0.5},
        at=START + timedelta(seconds=2),
    )
    done = store.set_job_status(
        JOB_ID,
        "succeeded",
        result_run_id=None,
        at=START + timedelta(seconds=3),
    )
    assert running["last_sequence"] == 2
    assert heartbeat["sequence"] == 3
    assert done["last_sequence"] == 4
    events = cast(list[dict[str, object]], store.get_job(JOB_ID)["events"])
    assert [row["event_type"] for row in events] == ["created", "status", "heartbeat", "status"]
    with pytest.raises(DataError, match="terminal job"):
        store.append_job_event(JOB_ID, event_type="log", payload={"message": "late"})


def test_backdated_job_event_is_refused(tmp_path: Path) -> None:
    store = JobStore(tmp_path)
    store.create_job(kind="validation_suite", request={}, job_id=JOB_ID, at=START)
    store.set_job_status(JOB_ID, "running", at=START + timedelta(seconds=5))
    with pytest.raises(DataError, match="precedes prior job update"):
        store.append_job_event(
            JOB_ID, event_type="heartbeat", payload={}, at=START + timedelta(seconds=1)
        )
    with pytest.raises(DataError, match="precedes prior job update"):
        store.set_job_status(JOB_ID, "succeeded", at=START + timedelta(seconds=1))
    events = cast(list[dict[str, object]], store.get_job(JOB_ID)["events"])
    assert [row["event_type"] for row in events] == ["created", "status"]


def test_finished_job_refuses_a_status_change_or_an_added_result(tmp_path: Path) -> None:
    store = JobStore(tmp_path)
    store.create_job(kind="validation_suite", request={}, job_id=JOB_ID, at=START)
    store.set_job_status(JOB_ID, "running", at=START + timedelta(seconds=1))
    store.set_job_status(JOB_ID, "succeeded", at=START + timedelta(seconds=2))
    with pytest.raises(DataError, match="cannot transition terminal job"):
        store.set_job_status(JOB_ID, "running", at=START + timedelta(seconds=3))
    with pytest.raises(DataError, match="cannot append to terminal job"):
        store.append_job_result(JOB_ID, {"ok": True}, at=START + timedelta(seconds=3))
    job = store.get_job(JOB_ID)
    assert job["status"] == "succeeded"
    assert job["last_sequence"] == 3


def test_job_id_that_already_exists_is_refused(tmp_path: Path) -> None:
    store = JobStore(tmp_path)
    store.create_job(kind="test", request={}, job_id=JOB_ID, at=START)
    with pytest.raises(DataError, match="already exists"):
        store.create_job(kind="test", request={}, job_id=JOB_ID)


def test_reserved_created_event_type_is_refused(tmp_path: Path) -> None:
    store = JobStore(tmp_path)
    store.create_job(kind="test", request={}, job_id=JOB_ID, at=START)
    with pytest.raises(DataError, match="event type"):
        store.append_job_event(JOB_ID, event_type="created", payload={})


def test_unknown_job_status_is_refused(tmp_path: Path) -> None:
    store = JobStore(tmp_path)
    store.create_job(kind="test", request={}, job_id=JOB_ID, at=START)
    with pytest.raises(DataError, match="unsupported job status"):
        store.set_job_status(JOB_ID, cast(JobStatus, "unknown"))


def test_failed_job_needs_a_terminal_error(tmp_path: Path) -> None:
    store = JobStore(tmp_path)
    store.create_job(kind="test", request={}, job_id=JOB_ID, at=START)
    with pytest.raises(DataError, match="requires terminal_error"):
        store.set_job_status(JOB_ID, "failed")


def test_error_and_result_run_are_only_allowed_on_failed_and_succeeded_jobs(
    tmp_path: Path,
) -> None:
    run_dir = tmp_path / "runs" / RUN_ID
    run_dir.mkdir(parents=True)
    (run_dir / "manifest.json").write_text("{}", encoding="utf-8")
    store = JobStore(tmp_path)
    store.create_job(kind="test", request={}, job_id=JOB_ID, at=START)
    with pytest.raises(DataError, match="only valid for failed"):
        store.set_job_status(JOB_ID, "running", terminal_error="bad")
    with pytest.raises(DataError, match="only valid for succeeded"):
        store.set_job_status(JOB_ID, "running", result_run_id=RUN_ID)
    assert store.get_job(JOB_ID)["status"] == "queued"


def test_invalid_job_transition_is_refused(tmp_path: Path) -> None:
    store = JobStore(tmp_path)
    store.create_job(kind="test", request={}, job_id=JOB_ID, at=START)
    with pytest.raises(DataError, match="invalid job transition"):
        store.set_job_status(JOB_ID, "succeeded", at=START)
    assert store.get_job(JOB_ID)["status"] == "queued"


def test_concurrent_direct_heavyweight_requests_admit_exactly_one(tmp_path: Path) -> None:
    assert JobStore(tmp_path).heavyweight_job_capacity()["active_count"] == 0
    barrier = threading.Barrier(2)

    def reserve(kind: str, job_id: str) -> tuple[str, str]:
        barrier.wait()
        try:
            JobStore(tmp_path).create_job(kind=kind, request={}, job_id=job_id)
        except DataError as exc:
            return "blocked", str(exc)
        return "admitted", job_id

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [
            pool.submit(reserve, "ml_train", "01010101-0101-4101-8101-010101010101"),
            pool.submit(reserve, "kronos_forecast", "02020202-0202-4202-8202-020202020202"),
        ]
    results = [future.result() for future in futures]
    assert sorted(status for status, _ in results) == ["admitted", "blocked"]
    assert "heavyweight job capacity is occupied" in next(
        detail for status, detail in results if status == "blocked"
    )
    capacity = JobStore(tmp_path).heavyweight_job_capacity()
    assert capacity["limit"] == 1
    assert capacity["active_count"] == 1
    assert capacity["busy"] is True


def test_generic_research_and_suite_kinds_remain_reserved(tmp_path: Path) -> None:
    for kind in ("research:event-study", "suite:anything"):
        with pytest.raises(DataError, match="reserved"):
            JobStore(tmp_path).create_job(kind=kind, request={})


def test_job_request_must_be_finite_json_and_the_home_root_a_real_folder(tmp_path: Path) -> None:
    external = tmp_path / "external"
    external.mkdir()
    (tmp_path / "linked").mkdir()
    (tmp_path / "linked" / "control").symlink_to(external, target_is_directory=True)
    with pytest.raises(DataError, match="must not be a symlink"):
        JobStore(tmp_path / "linked").list_jobs()

    store = JobStore(tmp_path / "clean")
    with pytest.raises(DataError, match="finite JSON"):
        store.create_job(kind="validation_suite", request={"entry_z": float("nan")})
    assert store.list_jobs() == []


def test_job_event_windows_remain_bounded_past_ten_thousand_rows(tmp_path: Path) -> None:
    store = JobStore(tmp_path)
    store.create_job(kind="validation_suite", request={"symbol": "AAPL"}, job_id=JOB_ID, at=START)
    total = 10_005
    occurred_at = START.isoformat(timespec="microseconds").replace("+00:00", "Z")
    database = tmp_path / "control" / DATABASE_NAME
    with sqlite3.connect(database) as connection:
        connection.executemany(
            "INSERT INTO job_events VALUES (?, ?, 'log', ?, ?)",
            (
                (JOB_ID, sequence, occurred_at, json.dumps({"index": sequence}))
                for sequence in range(2, total + 1)
            ),
        )
        connection.execute("UPDATE jobs SET last_sequence = ? WHERE job_id = ?", (total, JOB_ID))

    default_window = store.get_job(JOB_ID)
    default_events = cast(list[dict[str, object]], default_window["events"])
    assert [event["sequence"] for event in default_events[:2]] == [1, 2]
    assert default_events[-1]["sequence"] == 200
    assert default_window["event_total"] == total
    assert default_window["events_has_more"] is True
    assert default_window["events_truncated"] is True

    middle = store.get_job(JOB_ID, event_limit=3, event_offset=10_000)
    middle_events = cast(list[dict[str, object]], middle["events"])
    assert [event["sequence"] for event in middle_events] == [10_001, 10_002, 10_003]
    assert middle["events_has_more"] is True

    tail = store.get_job(JOB_ID, event_limit=3, event_tail=True)
    tail_events = cast(list[dict[str, object]], tail["events"])
    assert [event["sequence"] for event in tail_events] == [10_003, 10_004, 10_005]
    assert tail["event_tail"] is True
    assert tail["events_has_more"] is True

    prior_tail = store.get_job(JOB_ID, event_limit=3, event_offset=3, event_tail=True)
    prior_events = cast(list[dict[str, object]], prior_tail["events"])
    assert [event["sequence"] for event in prior_events] == [10_000, 10_001, 10_002]

    final = store.get_job(JOB_ID, event_limit=3, event_offset=10_003)
    final_events = cast(list[dict[str, object]], final["events"])
    assert [event["sequence"] for event in final_events] == [10_004, 10_005]
    assert final["events_has_more"] is False
    assert final["events_truncated"] is False

    with pytest.raises(DataError, match="limit must be in 1..500"):
        store.get_job(JOB_ID, event_limit=501)


def test_nonterminal_jobs_reconcile_after_restart(tmp_path: Path) -> None:
    store = JobStore(tmp_path)
    queued = store.create_job(
        kind="kronos_eval", request={"symbol": "AAPL"}, job_id=JOB_ID, at=START
    )
    assert queued["status"] == "queued"

    assert store.reconcile_interrupted_jobs(at=START + timedelta(seconds=59)) == []
    rows = store.reconcile_interrupted_jobs(at=START + timedelta(minutes=1))
    assert len(rows) == 1
    assert rows[0]["status"] == "failed"
    assert rows[0]["terminal_error"] == "process restarted before terminal job status"
    assert store.get_job(JOB_ID)["last_sequence"] == 2
    assert store.reconcile_interrupted_jobs(at=START + timedelta(minutes=2)) == []


def test_job_cancellation_request_is_durable_idempotent_and_not_terminal(tmp_path: Path) -> None:
    store = JobStore(tmp_path)
    store.create_job(kind="validation_suite", request={"symbol": "AAPL"}, job_id=JOB_ID, at=START)

    requested = store.request_job_cancellation(
        JOB_ID, actor="owner", reason="stop this workload", at=START + timedelta(seconds=1)
    )
    repeated = store.request_job_cancellation(
        JOB_ID, actor="owner", reason="repeat request", at=START + timedelta(seconds=2)
    )
    assert requested == repeated == {"job_id": JOB_ID, "status": "cancellation_requested"}
    assert store.job_cancellation_requested(JOB_ID) is True
    job = store.get_job(JOB_ID)
    assert job["status"] == "queued"
    events = cast(list[dict[str, object]], job["events"])
    assert [event["event_type"] for event in events] == ["created", "cancel_requested"]
    assert events[-1]["payload"] == {"actor": "owner", "reason": "stop this workload"}

    store.set_job_status(JOB_ID, "cancelled", at=START + timedelta(seconds=3))
    assert store.job_cancellation_requested(JOB_ID) is False
    assert store.request_job_cancellation(
        JOB_ID, actor="owner", reason="late request", at=START + timedelta(seconds=4)
    ) == {"job_id": JOB_ID, "status": "already_terminal"}


def test_resumed_job_accepts_a_new_cancellation_request(tmp_path: Path) -> None:
    store = JobStore(tmp_path)
    store.create_job(kind="validation_suite", request={"symbol": "AAPL"}, job_id=JOB_ID, at=START)
    store.request_job_cancellation(
        JOB_ID, actor="owner", reason="cancel first lease", at=START + timedelta(seconds=1)
    )
    store.set_job_status(JOB_ID, "cancelled", at=START + timedelta(seconds=2))

    # A resumed job appends this audited transition before it reuses the same job id. Build the
    # exact journal state directly.
    resumed_at = (
        (START + timedelta(seconds=3)).isoformat(timespec="microseconds").replace("+00:00", "Z")
    )
    database = tmp_path / "control" / DATABASE_NAME
    with sqlite3.connect(database) as connection:
        connection.execute(
            "INSERT INTO job_events VALUES (?, 4, 'status', ?, ?)",
            (
                JOB_ID,
                resumed_at,
                json.dumps(
                    {"from": "cancelled", "resume": True, "to": "queued"},
                    sort_keys=True,
                    separators=(",", ":"),
                ),
            ),
        )
        connection.execute(
            """UPDATE jobs SET status = 'queued', updated_at = ?, heartbeat_at = ?,
            last_sequence = 4 WHERE job_id = ?""",
            (resumed_at, resumed_at, JOB_ID),
        )

    assert store.job_cancellation_requested(JOB_ID) is False
    second = store.request_job_cancellation(
        JOB_ID, actor="owner", reason="cancel resumed lease", at=START + timedelta(seconds=4)
    )
    assert second == {"job_id": JOB_ID, "status": "cancellation_requested"}
    assert store.job_cancellation_requested(JOB_ID) is True
    events = cast(list[dict[str, object]], store.get_job(JOB_ID)["events"])
    assert [event["event_type"] for event in events].count("cancel_requested") == 2


def test_fresh_running_heartbeat_is_not_reconciled(tmp_path: Path) -> None:
    store = JobStore(tmp_path)
    store.create_job(kind="validation_suite", request={}, job_id=JOB_ID, at=START)
    store.set_job_status(JOB_ID, "running", at=START + timedelta(seconds=50))
    store.append_job_event(
        JOB_ID, event_type="heartbeat", payload={"step": 1}, at=START + timedelta(seconds=100)
    )

    assert (
        store.reconcile_interrupted_jobs(stale_after_seconds=60, at=START + timedelta(seconds=150))
        == []
    )
    reconciled = store.reconcile_interrupted_jobs(
        stale_after_seconds=60, at=START + timedelta(seconds=160)
    )
    assert [row["job_id"] for row in reconciled] == [JOB_ID]
