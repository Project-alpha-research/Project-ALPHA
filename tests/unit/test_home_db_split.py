"""The final check's slots and the durable jobs stand on `home_db`.

`old_home_store_v7.sqlite3.gz` is a synthetic store made by the code on main before the split
(the old control store and the old slot writer): schema version 7, all old tables and triggers,
one spent slot with its result and one running job. The path must read it and append to it
with no migration, and must not touch its version or its other tables.
"""

from __future__ import annotations

import gzip
import multiprocessing
import sqlite3
import uuid
from datetime import UTC, datetime, timedelta, timezone
from multiprocessing.queues import Queue
from multiprocessing.synchronize import Barrier
from pathlib import Path

import pytest

from alpha_cli import home_db, reserved_slots
from alpha_cli.job_store import JobStore
from alpha_core import DataError

FIXTURE = Path(__file__).parents[1] / "fixtures" / "old_home_store_v7.sqlite3.gz"
DB = Path("control") / "workstation.sqlite3"
OLD_JOB = "00000000-0000-4000-8000-000000000001"
NOW = datetime(2026, 2, 1, tzinfo=UTC)


def _frozen(n: int) -> dict[str, str]:
    return {
        "run_id": f"run{n:013d}",
        "rule": "synthetic",
        "symbol": f"SY{n}",
        "spec_sha256": "a" * 64,
        "test_key_sha256": reserved_slots.sha256(["key", n]),
        "family_asset": f"synthetic|SY{n}",
    }


def _schema(home: Path) -> tuple[int, list[tuple[str, str]]]:
    with sqlite3.connect(home / DB) as connection:
        version = int(connection.execute("PRAGMA user_version").fetchone()[0])
        objects = connection.execute(
            "SELECT type, name FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' ORDER BY name"
        ).fetchall()
    return version, objects


def _old_home(tmp_path: Path) -> Path:
    (tmp_path / "control").mkdir()
    (tmp_path / DB).write_bytes(gzip.decompress(FIXTURE.read_bytes()))
    return tmp_path


def test_an_old_home_reads_and_appends_with_no_migration(tmp_path: Path) -> None:
    home = _old_home(tmp_path)
    before = _schema(home)
    assert before[0] == 7 and len(before[1]) > 60
    [spent] = reserved_slots.receipts(home)
    assert spent["slot"] == 1 and spent["frozen"] == _frozen(1) | {
        "symbol": "SYN",
        "family_asset": "synthetic|SYN",
    }
    assert spent["result"]["reserved"] == {"note": "synthetic"}
    with pytest.raises(DataError, match="already confirmed once"):
        reserved_slots.take_slot(home, frozen=spent["frozen"], now=NOW)
    assert reserved_slots.take_slot(home, frozen=_frozen(2), now=NOW)["slot"] == 2

    jobs = JobStore(home)
    assert jobs.get_job(OLD_JOB)["status"] == "running"
    assert (
        jobs.append_job_event(OLD_JOB, event_type="heartbeat", payload={"n": 2}, at=NOW)["sequence"]
        == 4
    )
    jobs.set_job_status(OLD_JOB, "succeeded", at=NOW)
    new = jobs.create_job(kind="ml:synthetic", request={"n": 1}, at=NOW)
    assert [row["job_id"] for row in jobs.list_jobs()] == sorted([OLD_JOB, str(new["job_id"])])

    assert _schema(home) == before
    with sqlite3.connect(home / DB) as connection:
        assert tuple(connection.execute("SELECT count(*) FROM jobs").fetchone()) == (2,)


def test_a_fresh_home_with_only_the_final_check_gets_only_the_slot_tables(tmp_path: Path) -> None:
    assert reserved_slots.receipts(tmp_path) == []
    assert not (tmp_path / "control").exists()
    reserved_slots.take_slot(tmp_path, frozen=_frozen(1), now=NOW)
    assert _schema(tmp_path) == (
        0,
        [("table", "reserved_slot_receipts"), ("table", "reserved_slot_results")],
    )
    JobStore(tmp_path).create_job(kind="ml:synthetic", request={}, at=NOW)
    version, objects = _schema(tmp_path)
    assert version == 0
    assert {name for _, name in objects} == {
        "idx_job_project",
        "job_events",
        "jobs",
        "reserved_slot_receipts",
        "reserved_slot_results",
    }
    assert len(JobStore(tmp_path).list_jobs()) == 1
    assert len(reserved_slots.receipts(tmp_path)) == 1


def test_the_slot_read_never_creates_or_writes(tmp_path: Path) -> None:
    home = _old_home(tmp_path)
    (home / DB).chmod(0o444)
    try:
        assert len(reserved_slots.receipts(home)) == 1
    finally:
        (home / DB).chmod(0o644)
    with pytest.raises(DataError, match="symlink"):
        (tmp_path / "linked").mkdir()
        (tmp_path / "linked" / "control").symlink_to(home / "control")
        reserved_slots.receipts(tmp_path / "linked")


def test_the_json_codec_keeps_sorted_compact_finite_objects() -> None:
    clean = home_db.json_object({"b": [1, 2.5, None, True], "a": {"x": "y"}}, "job request")
    assert home_db.canonical_json(clean, "job request") == '{"a":{"x":"y"},"b":[1,2.5,null,true]}'
    assert home_db.decode_json('{"b":[1],"a":null}', "job request") == {"a": None, "b": [1]}
    too_deep: object = "leaf"
    for _ in range(17):
        too_deep = {"k": too_deep}
    for bad, words in (
        ({"n": float("nan")}, "finite JSON values"),
        ({"n": float("inf")}, "finite JSON values"),
        ({1: "x"}, "non-empty strings"),
        ({"": "x"}, "non-empty strings"),
        ({"a\x00": 1}, "non-empty strings"),
        ({"n": object()}, "finite JSON values"),
        (too_deep, "nesting exceeds 16 levels"),
        ({"big": "x" * 65_536}, "exceeds 65536 bytes"),
    ):
        with pytest.raises(DataError, match=words):
            home_db.json_object(bad, "job request")  # type: ignore[arg-type]
    with pytest.raises(DataError, match="expected a JSON object"):
        home_db.json_object([1], "job request")  # type: ignore[arg-type]
    for stored, words in (
        (b"{}", "is not text"),
        (None, "is not text"),
        ("{", "invalid job request"),
    ):
        with pytest.raises(DataError, match=words):
            home_db.decode_json(stored, "job request")


def test_the_row_checks_reject_unsafe_text_ids_and_pages() -> None:
    assert home_db.required_text("  kind  ", "kind") == "kind"
    for bad in (1, None, "", "   ", "a\x00b", "x" * 8_193):
        with pytest.raises(DataError, match="invalid control kind"):
            home_db.required_text(bad, "kind")
    canonical = "9f1c2b3a-4d5e-4f60-8a7b-0c1d2e3f4a5b"
    assert home_db.canonical_uuid(canonical, "id") == canonical
    assert home_db.new_uuid(canonical, "id") == canonical
    assert uuid.UUID(home_db.new_uuid(None, "id")).version == 4
    for bad_id in (canonical.upper(), canonical.replace("-", ""), "nope", ""):
        with pytest.raises(DataError, match="canonical UUID"):
            home_db.canonical_uuid(bad_id, "id")
    assert home_db.page(500, 0) == (500, 0)
    for limit, offset in ((0, 0), (501, 0), (True, 0), (1, -1), (1, True)):
        with pytest.raises(DataError, match="control query"):
            home_db.page(limit, offset)


def test_the_timestamp_is_utc_microseconds_and_needs_a_zone() -> None:
    assert home_db.stamp(NOW) == "2026-02-01T00:00:00.000000Z"
    local = datetime(2026, 2, 1, 3, 4, 5, 6, tzinfo=timezone(timedelta(hours=-5)))
    assert home_db.stamp(local) == "2026-02-01T08:04:05.000006Z"
    assert home_db.stamp().endswith("Z")
    with pytest.raises(DataError, match="timezone-aware"):
        home_db.stamp(datetime(2026, 2, 1))


def _race(home: str, n: int, barrier: Barrier, queue: Queue[str]) -> None:
    barrier.wait()
    try:
        reserved_slots.take_slot(Path(home), frozen=_frozen(n), now=NOW)
        queue.put("won")
    except DataError as exc:
        queue.put(str(exc))


def test_two_processes_racing_for_the_last_slot_spend_it_once(tmp_path: Path) -> None:
    for n in range(1, reserved_slots.SLOTS):
        reserved_slots.take_slot(tmp_path, frozen=_frozen(n), now=NOW)
    context = multiprocessing.get_context("spawn")
    barrier, queue = context.Barrier(2), context.Queue()
    racers = [
        context.Process(target=_race, args=(str(tmp_path), n, barrier, queue)) for n in (10, 11)
    ]
    for racer in racers:
        racer.start()
    for racer in racers:
        racer.join(60)
    outcomes = sorted(queue.get(timeout=5) for _ in racers)
    assert outcomes[1] == "won" and "all 10 reserved-period slots are used" in outcomes[0]
    assert [row["slot"] for row in reserved_slots.receipts(tmp_path)] == list(range(1, 11))
