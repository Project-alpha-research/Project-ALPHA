"""JSON checks, paths, job processes, job runners, service status, preflight, exchanges and the
experiment list live outside _ml."""

from __future__ import annotations

from types import ModuleType

import pytest

from alpha_web import (
    _ml,
    _ml_exchanges,
    _ml_experiment_list,
    _ml_experiment_preflight,
    _ml_job_process,
    _ml_job_runner,
    _ml_json,
    _ml_paths,
    _ml_service_status,
)

MOVED: dict[ModuleType, tuple[str, ...]] = {
    _ml_json: (
        "MlError",
        "MlNotFoundError",
        "MlBusyError",
        "_MAX_CONTROL_JSON_BYTES",
        "_reject_constant",
        "_reject_duplicate_pairs",
        "_json_object",
        "_object",
        "_objects",
        "_finite",
        "_optional_finite",
        "_canonical_json",
        "_page",
    ),
    _ml_paths: (
        "_ID",
        "_worker_project",
        "_ml_root",
        "_safe_id",
        "_resource_dir",
        "_exchange_dir",
    ),
    _ml_job_process: (
        "_DURABLE_HEARTBEAT_INTERVAL_S",
        "_DURABLE_HEARTBEAT_TIMEOUT_S",
        "_DURABLE_TERMINAL_RECOVERY_TIMEOUT_S",
        "_journal",
        "_renew_job_heartbeat",
        "_finish_failed_lease_journal",
        "_finish_lease_journal",
        "_sanitize_message",
        "_parse_process_output",
        "_run_process",
    ),
    _ml_job_runner: (
        "_execute_job",
        "_start_job",
        "_execute_pipeline",
        "_start_pipeline",
        "_create_job",
    ),
    _ml_service_status: (
        "_TERMINAL_STATUSES",
        "_ACTIVE_STATUSES",
        "_durable_jobs",
        "_heavy_busy",
        "_heavy_capacity",
        "readiness",
        "_has_input_producer",
        "service_status",
    ),
    _ml_experiment_preflight: (
        "_preflight_check",
        "_aligned_history_count",
        "_store_spec",
        "_spec_complete",
        "experiment_preflight",
    ),
    _ml_exchanges: (
        "_contract",
        "_declared_membership_status",
        "_exchange_summary",
        "list_exchanges",
        "exchange_detail",
        "exchange_result",
        "evaluate_exchange",
    ),
    _ml_experiment_list: (
        "_job_exchange",
        "_diagnostic_metrics",
        "list_experiments",
    ),
}


@pytest.mark.parametrize(
    ("module", "name"),
    [(module, name) for module, names in MOVED.items() for name in names],
)
def test_moved_name_is_defined_once_in_its_new_module(module: ModuleType, name: str) -> None:
    value = vars(module)[name]
    if callable(value) and hasattr(value, "__module__"):
        assert value.__module__ == module.__name__
    assert name not in _ml.__all__
    # _ml may import a name it uses, but never holds its own copy.
    if name in vars(_ml):
        assert vars(_ml)[name] is value


def test_ml_action_type_is_defined_in_the_job_runner() -> None:
    assert "MlAction" not in _ml.__all__
    assert vars(_ml)["MlAction"] is vars(_ml_job_runner)["MlAction"]


def test_ml_all_lists_only_what_ml_defines() -> None:
    for name in _ml.__all__:
        assert getattr(_ml, name).__module__ == _ml.__name__
