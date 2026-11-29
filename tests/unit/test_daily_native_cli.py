"""Public daily CLI wiring with artificial data; no real-market acceptance or user approval."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from alpha_cli import _native_rule_environment, research_cmds
from alpha_cli.control_store import ControlStore
from alpha_cli.main import app
from alpha_core import DataError
from tests.unit.test_research_control_store import PROJECT_ID

REMOVED_NATIVE_MODULES = (
    "alpha_cli._native_rule_artifacts",
    "alpha_cli._native_daily_rule_artifacts",
    "alpha_cli._native_rule_projection",
    "alpha_cli._native_daily_rule_projection",
    "alpha_cli._native_loop_admission",
    "alpha_cli._native_daily_rule_container",
    "alpha_cli._native_daily_rule_history",
    "alpha_cli._native_rule_authority",
    "alpha_cli._native_rule_protocol",
    "alpha_cli._native_daily_rule_protocol",
    "alpha_cli._native_rule_study",
    "alpha_cli._native_daily_rule_study",
    "alpha_cli._native_rule_economics",
    "alpha_cli._native_daily_rule_identity",
)


@pytest.mark.parametrize("crowding", [False, True])
def test_existing_non_daily_d0_dispatch_and_hash_are_unchanged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, crowding: bool
) -> None:
    payload = {
        "protocol": {
            "d0_operator": {"name": "bybit_btcusdt_crowding_reversal" if crowding else "legacy"}
        }
    }
    validator = "validate_crypto_d0_contract" if crowding else "validate_d0_pilot_contract"
    fingerprinter = "crypto_d0_execution_fingerprint" if crowding else "d0_execution_fingerprint"
    runner = "run_crypto_crowding_pilot" if crowding else "run_synthetic_pilot"
    calls: list[tuple[str, object]] = []

    def validate(value: object) -> dict[str, object]:
        calls.append(("validate", value))
        return {"selected": validator}

    def fingerprint(value: object) -> str:
        calls.append(("fingerprint", value))
        return "unchanged-hash"

    def run(root: Path, **kwargs: object) -> dict[str, Any]:
        calls.append(("run", (root, kwargs)))
        return {"selected": runner}

    monkeypatch.setattr(research_cmds, validator, validate)
    monkeypatch.setattr(research_cmds, fingerprinter, fingerprint)
    monkeypatch.setattr(research_cmds, runner, run)
    assert research_cmds._validate_registered_d0_contract(payload) == {"selected": validator}
    assert research_cmds._registered_d0_execution_fingerprint(payload) == "unchanged-hash"
    assert research_cmds._run_registered_d0_pilot(
        tmp_path, project_id=PROJECT_ID, contract_id="contract", contract=payload
    ) == {"selected": runner}
    assert calls == [
        ("validate", payload),
        ("fingerprint", payload),
        (
            "run",
            (tmp_path, {"project_id": PROJECT_ID, "contract_id": "contract", "contract": payload}),
        ),
    ]


def test_daily_draft_command_and_native_entry_modules_are_gone() -> None:
    result = CliRunner().invoke(app, ["research", "--help"])
    assert result.exit_code == 0, result.output
    assert "draft-daily" not in result.output
    assert "draft" in result.output
    for module in ("alpha_cli.daily_native_cmds", "alpha_cli._native_rule_completion"):
        assert importlib.util.find_spec(module) is None, module


def test_daily_binding_and_native_readers_are_gone() -> None:
    for module in REMOVED_NATIVE_MODULES:
        assert importlib.util.find_spec(module) is None, module
    assert not hasattr(ControlStore, "daily_rule_history")
    for name in ("DAILY_GUARD_FILES", "rule_implementation_fingerprints"):
        assert not hasattr(_native_rule_environment, name), name
    assert callable(_native_rule_environment.measure_rule_environment)


@pytest.mark.parametrize(
    "schema", ["FrozenRulePositionsPlanV1", "FrozenRuleCostedPlanV1", "FrozenDailyRulePlanV1"]
)
def test_rule_plan_schemas_have_no_branch_of_their_own(schema: str) -> None:
    from alpha_cli.control_store import _daily_control_limit
    from alpha_cli.research_analysis_plan import validate_analysis_plan

    with pytest.raises(DataError, match="requires schema ResearchAnalysisPlanV1"):
        validate_analysis_plan({"schema": schema}, max_grid_cells=1)
    assert _daily_control_limit({"analysis_plan": {"schema": schema}}) == 65_536
