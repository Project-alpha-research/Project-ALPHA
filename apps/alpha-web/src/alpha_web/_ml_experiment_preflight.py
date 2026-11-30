"""Local prerequisite checks recomputed before the Workstation launches an ML experiment."""

from __future__ import annotations

import hashlib
import uuid
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, cast

from alpha_cli.ml_contract import MIN_ALIGNED_SESSIONS, MIN_SYMBOLS
from alpha_core import DataError
from alpha_web._catalog import _run_json
from alpha_web._ml_json import _canonical_json, _finite, _object, _objects
from alpha_web._ml_paths import _ml_root
from alpha_web._ml_service_status import service_status


def _preflight_check(
    check_id: str,
    passed: bool,
    message: str,
    recovery_action: str,
) -> dict[str, str]:
    return {
        "check_id": check_id,
        "state": "pass" if passed else "blocked",
        "message": message,
        "recovery_action": "" if passed else recovery_action,
    }


def _aligned_history_count(*, data_dir: Path, snapshot_id: str, universe: Sequence[str]) -> int:
    """Read the verified frozen snapshot through the CLI-owned PIT boundary."""
    aligned: set[float] | None = None
    for symbol in universe:
        payload = _object(
            _run_json(
                ["data", "candles", symbol, "--snapshot", snapshot_id, "--json"],
                data_dir=data_dir,
            ),
            "snapshot candles",
        )
        bars = _objects(payload.get("bars"), "snapshot bars")
        sessions: set[float] = set()
        for bar in bars:
            timestamp = _finite(bar.get("t"), "snapshot bar timestamp")
            sessions.add(timestamp)
        aligned = sessions if aligned is None else aligned.intersection(sessions)
    return len(aligned or ())


def _store_spec(spec: Mapping[str, Any], *, data_dir: Path) -> Path:
    """Publish the experiment spec as an immutable file named by its hash; return its path."""
    encoded = _canonical_json(dict(spec)).encode("utf-8")
    path = _ml_root(data_dir) / "specs" / f"{hashlib.sha256(encoded).hexdigest()}.json"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
        temporary.write_bytes(encoded)
        temporary.replace(path)
    return path


def _spec_complete(spec: Mapping[str, Any]) -> bool:
    """The objects the CLI input export reads; a spec without them cannot succeed."""
    if not all(
        isinstance(spec.get(key), dict) for key in ("split_policy", "stage_config", "seeds")
    ):
        return False
    costs = spec.get("costs")
    return isinstance(costs, dict) and all(
        isinstance(costs.get(key), int | float) and not isinstance(costs.get(key), bool)
        for key in ("fee_bps", "slippage_bps")
    )


def experiment_preflight(*, spec: Mapping[str, Any], data_dir: Path) -> dict[str, Any]:
    """Recompute every local prerequisite before the UI can launch an ML experiment."""
    status = service_status(data_dir=data_dir)
    experiment = spec
    selected_experiment_id = spec.get("experiment_id")
    snapshot_id = experiment.get("snapshot_id")
    universe_value = experiment.get("universe")
    universe = (
        cast(list[str], universe_value)
        if isinstance(universe_value, list)
        and all(isinstance(symbol, str) and symbol for symbol in universe_value)
        else []
    )
    active_job_id = status.get("active_job_id")

    history_count = 0
    history_readable = False
    if isinstance(snapshot_id, str) and snapshot_id and universe:
        try:
            history_count = _aligned_history_count(
                data_dir=data_dir,
                snapshot_id=snapshot_id,
                universe=universe,
            )
            history_readable = True
        except (DataError, OSError, RuntimeError):
            # The public projection intentionally does not repeat backend paths or raw store errors.
            history_readable = False

    snapshot_ready = isinstance(snapshot_id, str) and bool(snapshot_id) and history_readable
    worker_ready = status.get("worker_ready") is True
    universe_ready = len(universe) >= MIN_SYMBOLS
    history_ready = history_readable and history_count >= MIN_ALIGNED_SESSIONS
    capacity_ready = active_job_id is None
    spec_ready = _spec_complete(experiment)
    checks = [
        _preflight_check(
            "spec",
            spec_ready,
            "The experiment spec has its split, stage, cost and seed objects."
            if spec_ready
            else "The experiment spec lacks split_policy, stage_config, costs or seeds objects.",
            "Add split_policy, stage_config, costs (fee_bps, slippage_bps) and seeds objects.",
        ),
        _preflight_check(
            "snapshot",
            snapshot_ready,
            "The frozen snapshot is readable for every selected symbol."
            if snapshot_ready
            else "The experiment snapshot is missing or unreadable.",
            "Name a verified frozen snapshot in the experiment spec.",
        ),
        _preflight_check(
            "worker",
            worker_ready,
            "The isolated Qlib worker and input producer are ready."
            if worker_ready
            else "The isolated Qlib worker or input producer is unavailable.",
            "Repair the isolated worker readiness checks, then run preflight again.",
        ),
        _preflight_check(
            "universe",
            universe_ready,
            f"The frozen universe contains {len(universe)} symbols.",
            f"Freeze at least {MIN_SYMBOLS} symbols in the experiment universe.",
        ),
        _preflight_check(
            "aligned_history",
            history_ready,
            f"The snapshot provides {history_count} fully aligned sessions.",
            f"Provide at least {MIN_ALIGNED_SESSIONS} fully aligned sessions for every symbol.",
        ),
        _preflight_check(
            "active_job",
            capacity_ready,
            "The single heavyweight-job slot is available."
            if capacity_ready
            else "A heavyweight Qlib or Kronos job is already active.",
            "Wait for or cancel the active job before launching another.",
        ),
    ]
    return {
        "schema_version": 1,
        "experiment_id": (
            selected_experiment_id if isinstance(selected_experiment_id, str) else None
        ),
        "snapshot_id": snapshot_id if isinstance(snapshot_id, str) else None,
        "universe_count": len(universe),
        "aligned_sessions": history_count,
        "active_job_id": active_job_id if isinstance(active_job_id, str) else None,
        "ready": all(check["state"] == "pass" for check in checks),
        "checks": checks,
    }


__all__ = ["experiment_preflight"]
