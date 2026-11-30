"""Allowlisted ``alpha`` child processes for ML jobs and their durable journal writes.

A child started for a job keeps a durable lease heartbeat; a lost heartbeat or terminal write is
read back through ``alpha project job-*`` before one bounded retry, never assumed.
"""

from __future__ import annotations

import contextlib
import json
import logging
import subprocess
from pathlib import Path
from time import monotonic
from typing import Any, cast

from alpha_cli.durable_lease import (
    DEFAULT_HEARTBEAT_INTERVAL_SECONDS,
    DurableJobLease,
    terminate_and_reap,
)
from alpha_web._catalog import _cli_environment, _command, _run_json
from alpha_web._ml_json import MlError, _object
from alpha_web._ml_paths import _worker_project

_DURABLE_HEARTBEAT_INTERVAL_S = DEFAULT_HEARTBEAT_INTERVAL_SECONDS
_DURABLE_HEARTBEAT_TIMEOUT_S = 5.0
_DURABLE_TERMINAL_RECOVERY_TIMEOUT_S = 15.0


def _journal(
    args: list[str], *, data_dir: Path, timeout_seconds: float | None = None
) -> dict[str, Any]:
    if timeout_seconds is None:
        # inherit _run_json's bounded default — journal calls are never unbounded
        value = _run_json(args, data_dir=data_dir)
    else:
        value = _run_json(args, data_dir=data_dir, timeout_seconds=timeout_seconds)
    return _object(value, "durable job")


def _renew_job_heartbeat(job_id: str, *, data_dir: Path) -> bool:
    row = _journal(
        [
            "project",
            "job-event",
            job_id,
            "heartbeat",
            "--payload-json",
            '{"surface":"workstation_ml"}',
            "--json",
        ],
        data_dir=data_dir,
        timeout_seconds=_DURABLE_HEARTBEAT_TIMEOUT_S,
    )
    requested = row.get("cancel_requested")
    if not isinstance(requested, bool):
        raise MlError("durable heartbeat omitted its cancellation state")
    return requested


def _finish_failed_lease_journal(job_id: str, message: str, *, data_dir: Path) -> dict[str, Any]:
    """Resolve a lost heartbeat response after the lease has verified process cleanup.

    The failed heartbeat may have hidden an already committed cancellation request. Never
    extend the child's lease to resolve that uncertainty, or infer cancellation from an
    unavailable/invalid read. The CLI remains the authority for both the read and transition.
    """
    deadline = monotonic() + _DURABLE_HEARTBEAT_TIMEOUT_S + 3 * _DURABLE_TERMINAL_RECOVERY_TIMEOUT_S
    try:
        row = _journal(
            ["project", "job-cancel-requested", job_id, "--json"],
            data_dir=data_dir,
            timeout_seconds=_DURABLE_TERMINAL_RECOVERY_TIMEOUT_S,
        )
        requested = row.get("cancel_requested")
        if not isinstance(requested, bool):
            raise MlError("stopped job omitted its cancellation state")
    except (RuntimeError, OSError):
        logging.getLogger(__name__).exception("Job %s terminal state remains unverified", job_id)
        raise
    args = ["project", "job-status", job_id, "cancelled" if requested else "failed"]
    if not requested:
        args.extend(["--terminal-error", _sanitize_message(message, data_dir=data_dir)])
    return _finish_lease_journal([*args, "--json"], data_dir=data_dir, deadline=deadline)


def _finish_lease_journal(
    args: list[str], *, data_dir: Path, deadline: float | None = None
) -> dict[str, Any]:
    """Recover one uncertain terminal write, only after the lease verified child cleanup.

    A timed-out CLI may have committed. Read before retrying so a terminal transition is
    never repeated; persistent uncertainty keeps capacity reserved and emits an operator error.
    Cancellation reconciliation shares this existing aggregate budget after process cleanup.
    """
    if deadline is None:
        deadline = (
            monotonic() + _DURABLE_HEARTBEAT_TIMEOUT_S + 3 * _DURABLE_TERMINAL_RECOVERY_TIMEOUT_S
        )

    def bounded_journal(arguments: list[str], timeout: float) -> dict[str, Any]:
        remaining = deadline - monotonic()
        if remaining <= 0:
            raise MlError("stopped job terminal recovery budget exhausted")
        return _journal(arguments, data_dir=data_dir, timeout_seconds=min(timeout, remaining))

    try:
        return bounded_journal(args, _DURABLE_HEARTBEAT_TIMEOUT_S)
    except (RuntimeError, OSError):
        pass  # Reconcile the uncertain write through the same CLI-owned journal.
    job_id, expected = args[2:4]
    try:
        for attempt in range(2):
            row = bounded_journal(
                ["project", "job-show", job_id, "--json"],
                _DURABLE_TERMINAL_RECOVERY_TIMEOUT_S,
            )
            if row.get("status") == expected:
                return row
            if row.get("status") not in {"queued", "running"}:
                raise MlError("durable terminal state conflicts with the stopped child outcome")
            if attempt == 0:
                # The final read also covers a retry that committed before timeout.
                with contextlib.suppress(RuntimeError, OSError):
                    bounded_journal(args, _DURABLE_TERMINAL_RECOVERY_TIMEOUT_S)
        raise MlError("durable terminal write could not be verified")
    except (RuntimeError, OSError):
        logging.getLogger(__name__).exception("Job %s terminal state remains unverified", job_id)
        raise


def _sanitize_message(value: str, *, data_dir: Path) -> str:
    sanitized = value
    for raw, replacement in (
        (str(data_dir), "<ALPHA_DATA_DIR>"),
        (str(data_dir.resolve()), "<ALPHA_DATA_DIR>"),
        (str(_worker_project()), "<QLIB_WORKER>"),
        (str(_worker_project().resolve()), "<QLIB_WORKER>"),
    ):
        sanitized = sanitized.replace(raw, replacement)
    return sanitized[-2000:]


def _parse_process_output(stdout: str) -> dict[str, Any]:
    for line in reversed(stdout.splitlines()):
        try:
            value: object = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict) and all(isinstance(key, str) for key in value):
            return cast(dict[str, Any], value)
    raise MlError("alpha ml returned no machine-readable completion record")


def _run_process(
    args: list[str],
    *,
    data_dir: Path,
    timeout_seconds: int,
    job_id: str | None = None,
) -> tuple[int, str, str]:
    environment = _cli_environment(data_dir, args)
    if job_id is not None:
        process = subprocess.Popen(
            _command(args),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env=environment,
            start_new_session=True,
        )
        cancel_state = [False]

        def renew() -> None:
            cancel_state[0] = _renew_job_heartbeat(job_id, data_dir=data_dir)

        lease = DurableJobLease.start_for_process(
            process,
            renew=renew,
            fail_journal=lambda message: _finish_failed_lease_journal(
                job_id, message, data_dir=data_dir
            ),
            cancel_requested=lambda: cancel_state[0],
            cancel_journal=lambda: _finish_lease_journal(
                ["project", "job-status", job_id, "cancelled", "--json"],
                data_dir=data_dir,
            ),
            interval_seconds=_DURABLE_HEARTBEAT_INTERVAL_S,
            label="workstation ML child",
        )
        try:
            try:
                stdout, stderr = process.communicate(timeout=timeout_seconds)
            except subprocess.TimeoutExpired:
                terminate_and_reap(process)
                process.communicate()
                raise
        finally:
            lease.stop()
            lease.raise_if_cancelled()
            lease.raise_if_failed()
        return process.returncode, stdout, stderr
    completed = subprocess.run(
        _command(args),
        capture_output=True,
        text=True,
        env=environment,
        timeout=timeout_seconds,
        check=False,
    )
    return completed.returncode, completed.stdout, completed.stderr
