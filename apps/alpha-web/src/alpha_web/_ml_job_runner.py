"""Durable-journal ML jobs: create the journal row, then run one action or a fixed pipeline.

Each job runs its allowlisted ``alpha ml`` child on a daemon thread and records progress and its
terminal state through ``alpha project job-*``.
"""

from __future__ import annotations

import subprocess
import threading
from collections.abc import Mapping
from pathlib import Path
from typing import Literal, cast

from alpha_cli.durable_lease import DurableLeaseCancelled, DurableLeaseError
from alpha_web._catalog import _strip_ansi
from alpha_web._ml_job_process import (
    _journal,
    _parse_process_output,
    _run_process,
    _sanitize_message,
)
from alpha_web._ml_json import MlBusyError, MlError, _canonical_json

MlAction = Literal[
    "export-input",
    "prepare",
    "train",
    "import",
    "prepare-replay",
    "replay",
    "generate-experiment",
]


def _execute_job(
    job_id: str,
    action: MlAction,
    args: list[str],
    *,
    data_dir: Path,
    timeout_seconds: int,
) -> None:
    try:
        returncode, stdout, stderr = _run_process(
            args,
            data_dir=data_dir,
            timeout_seconds=timeout_seconds,
            job_id=job_id,
        )
        if returncode != 0:
            detail = _sanitize_message(
                _strip_ansi(stderr).strip() or _strip_ansi(stdout).strip(), data_dir=data_dir
            )
            _journal(
                [
                    "project",
                    "job-status",
                    job_id,
                    "failed",
                    "--terminal-error",
                    detail or f"alpha ml {action} exited {returncode}",
                    "--json",
                ],
                data_dir=data_dir,
            )
            return
        result = _parse_process_output(stdout)
        safe_result = {
            key: value
            for key, value in result.items()
            if key
            in {
                "status",
                "mode",
                "rows",
                "config_hash",
                "worker_lock_hash",
                "run_id",
                "authority",
                "label",
                "input_bundle_id",
                "project_id",
                "experiment_id",
                "symbols",
                "sessions",
                "folds",
            }
        }
        _journal(
            [
                "project",
                "job-event",
                job_id,
                "progress",
                "--payload-json",
                _canonical_json(cast(dict[str, object], safe_result)),
                "--json",
            ],
            data_dir=data_dir,
        )
        status_args = ["project", "job-status", job_id, "succeeded"]
        run_id = result.get("run_id")
        if action == "replay" and isinstance(run_id, str):
            status_args.extend(["--result-run-id", run_id])
        status_args.append("--json")
        _journal(status_args, data_dir=data_dir)
    except (DurableLeaseCancelled, DurableLeaseError):
        return
    except subprocess.TimeoutExpired:
        _journal(
            [
                "project",
                "job-status",
                job_id,
                "failed",
                "--terminal-error",
                f"alpha ml {action} exceeded {timeout_seconds} seconds",
                "--json",
            ],
            data_dir=data_dir,
        )
    except (MlError, OSError, RuntimeError) as exc:
        _journal(
            [
                "project",
                "job-status",
                job_id,
                "failed",
                "--terminal-error",
                _sanitize_message(str(exc), data_dir=data_dir),
                "--json",
            ],
            data_dir=data_dir,
        )


def _start_job(
    job_id: str,
    action: MlAction,
    args: list[str],
    *,
    data_dir: Path,
    timeout_seconds: int,
) -> None:
    threading.Thread(
        target=_execute_job,
        args=(job_id, action, args),
        kwargs={"data_dir": data_dir, "timeout_seconds": timeout_seconds},
        daemon=True,
        name=f"alpha-ml-{action}-{job_id[:8]}",
    ).start()


def _execute_pipeline(
    job_id: str,
    steps: list[tuple[str, list[str], int]],
    *,
    data_dir: Path,
) -> None:
    """Run a fixed CLI-owned export→prepare pipeline under one durable journal."""
    try:
        for step, args, timeout_seconds in steps:
            try:
                returncode, stdout, stderr = _run_process(
                    args,
                    data_dir=data_dir,
                    timeout_seconds=timeout_seconds,
                    job_id=job_id,
                )
            except (DurableLeaseCancelled, DurableLeaseError):
                return
            except subprocess.TimeoutExpired:
                _journal(
                    [
                        "project",
                        "job-status",
                        job_id,
                        "failed",
                        "--terminal-error",
                        f"alpha ml {step} exceeded {timeout_seconds} seconds",
                        "--json",
                    ],
                    data_dir=data_dir,
                )
                return
            if returncode != 0:
                detail = _sanitize_message(
                    _strip_ansi(stderr).strip() or _strip_ansi(stdout).strip(), data_dir=data_dir
                )
                _journal(
                    [
                        "project",
                        "job-status",
                        job_id,
                        "failed",
                        "--terminal-error",
                        detail or f"alpha ml {step} exited {returncode}",
                        "--json",
                    ],
                    data_dir=data_dir,
                )
                return
            result = _parse_process_output(stdout)
            safe_result: dict[str, object] = {"step": step}
            for key in (
                "status",
                "input_bundle_id",
                "project_id",
                "experiment_id",
                "snapshot_hash",
                "symbols",
                "sessions",
                "rows",
                "folds",
                "config_hash",
                "worker_lock_hash",
            ):
                value = result.get(key)
                if isinstance(value, str | int | float | bool) or value is None:
                    safe_result[key] = value
            _journal(
                [
                    "project",
                    "job-event",
                    job_id,
                    "progress",
                    "--payload-json",
                    _canonical_json(safe_result),
                    "--json",
                ],
                data_dir=data_dir,
            )
        _journal(
            ["project", "job-status", job_id, "succeeded", "--json"],
            data_dir=data_dir,
        )
    except (MlError, OSError, RuntimeError) as exc:
        _journal(
            [
                "project",
                "job-status",
                job_id,
                "failed",
                "--terminal-error",
                _sanitize_message(str(exc), data_dir=data_dir),
                "--json",
            ],
            data_dir=data_dir,
        )


def _start_pipeline(
    job_id: str,
    steps: list[tuple[str, list[str], int]],
    *,
    data_dir: Path,
) -> None:
    threading.Thread(
        target=_execute_pipeline,
        args=(job_id, steps),
        kwargs={"data_dir": data_dir},
        daemon=True,
        name=f"alpha-ml-generate-{job_id[:8]}",
    ).start()


def _create_job(
    *,
    data_dir: Path,
    kind: str,
    request: Mapping[str, object],
) -> str:
    args = ["project", "job-create", kind, "--request-json", _canonical_json(request), "--json"]
    try:
        job = _journal(args, data_dir=data_dir)
    except RuntimeError as exc:
        if "heavyweight job capacity is occupied" in str(exc):
            raise MlBusyError("one heavyweight Qlib or Kronos job is already active") from exc
        raise
    job_id = job.get("job_id")
    if not isinstance(job_id, str):
        raise MlError("durable job projection omitted job_id")
    _journal(["project", "job-status", job_id, "running", "--json"], data_dir=data_dir)
    return job_id
