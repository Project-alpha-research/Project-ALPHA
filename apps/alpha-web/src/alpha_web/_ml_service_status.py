"""Isolated Qlib worker readiness, heavyweight-job capacity and the ML service status projection."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any, cast

from alpha_cli.artifact_contract import sha256_file
from alpha_cli.job_capacity import HEAVYWEIGHT_JOB_CAPACITY, HEAVYWEIGHT_JOB_KINDS
from alpha_web._catalog import _run_json
from alpha_web._catalog import commands as _catalog_commands
from alpha_web._ml_json import MlError, _object, _objects
from alpha_web._ml_paths import _worker_project

_TERMINAL_STATUSES = {"succeeded", "failed", "cancelled"}
_ACTIVE_STATUSES = {"queued", "running"}


def _durable_jobs(*, data_dir: Path) -> list[dict[str, Any]]:
    value = _run_json(
        ["project", "job-list", "--limit", "100", "--offset", "0", "--json"],
        data_dir=data_dir,
    )
    return _objects(value, "durable job list")


def _heavy_busy(*, data_dir: Path) -> bool:
    return bool(_heavy_capacity(data_dir=data_dir)["busy"])


def _heavy_capacity(*, data_dir: Path) -> dict[str, Any]:
    value = _object(
        _run_json(["project", "job-capacity", "--json"], data_dir=data_dir),
        "heavyweight job capacity",
    )
    if (
        value.get("capacity_class") != "heavyweight"
        or value.get("limit") != HEAVYWEIGHT_JOB_CAPACITY
        or not isinstance(value.get("busy"), bool)
    ):
        raise MlError("invalid heavyweight job capacity projection")
    active = _objects(value.get("active_jobs"), "active heavyweight jobs")
    for row in active:
        if row.get("kind") not in HEAVYWEIGHT_JOB_KINDS:
            raise MlError("invalid heavyweight job kind in capacity projection")
        if row.get("status") not in _ACTIVE_STATUSES:
            raise MlError("invalid terminal job in active heavyweight capacity")
    if value.get("active_count") != len(active) or value["busy"] != (
        len(active) >= HEAVYWEIGHT_JOB_CAPACITY
    ):
        raise MlError("inconsistent heavyweight job capacity projection")
    value["active_jobs"] = active
    return value


def readiness(*, data_dir: Path) -> dict[str, Any]:
    project = _worker_project()
    lock = project / "uv.lock"
    root_qlib = importlib.util.find_spec("qlib") is not None
    root_lightgbm = importlib.util.find_spec("lightgbm") is not None
    project_present = (
        project.is_dir() and not project.is_symlink() and (project / "pyproject.toml").is_file()
    )
    lock_present = lock.is_file() and not lock.is_symlink()
    environment_present = (project / ".venv" / "pyvenv.cfg").is_file()
    return {
        "schema_version": 1,
        "worker_project_present": project_present,
        "worker_lock_present": lock_present,
        "worker_environment_present": environment_present,
        "worker_lock_hash": sha256_file(lock) if lock_present else None,
        "root_qlib_importable": root_qlib,
        "root_lightgbm_importable": root_lightgbm,
        "isolation_ready": project_present and lock_present and not root_qlib and not root_lightgbm,
        "heavy_job_limit": HEAVYWEIGHT_JOB_CAPACITY,
        "heavy_job_busy": _heavy_busy(data_dir=data_dir),
        "supported_modes": ["fake", "real"],
    }


def _has_input_producer(*, data_dir: Path) -> bool:
    return any(
        row.get("id") in {"ml export-input", "ml prepare-input"}
        for row in _catalog_commands(data_dir=data_dir)
    )


def service_status(*, data_dir: Path) -> dict[str, Any]:
    """Compact compatibility projection consumed by the v3 ML Research panel."""
    isolation = readiness(data_dir=data_dir)
    capacity = _heavy_capacity(data_dir=data_dir)
    active_jobs = cast(list[dict[str, Any]], capacity["active_jobs"])
    active = active_jobs[0] if active_jobs else None
    producer = _has_input_producer(data_dir=data_dir)
    isolation_ready = bool(isolation["isolation_ready"])
    message: str | None = None
    if not isolation_ready:
        message = "The isolated Qlib worker project/lock is unavailable or root isolation failed."
    elif not producer:
        message = (
            "Worker isolation is ready; the CLI-owned frozen-snapshot panel producer is "
            "not yet available."
        )
    elif active is not None:
        message = "One heavyweight Qlib or Kronos job is already active."
    return {
        "available": isolation_ready,
        "worker_ready": isolation_ready and producer,
        "isolation": "separate worker project, lock, process, and portable artifact boundary",
        "concurrency_limit": HEAVYWEIGHT_JOB_CAPACITY,
        "active_job_id": None if active is None else active.get("job_id"),
        "min_symbols": 20,
        "min_aligned_sessions": 756,
        "message": message,
    }


__all__ = ["readiness", "service_status"]
