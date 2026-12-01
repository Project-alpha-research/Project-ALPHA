"""Public daily CLI wiring with artificial data; no real-market acceptance or user approval."""

from __future__ import annotations

import importlib.util

import pytest

from alpha_cli import _native_rule_environment
from alpha_cli.control_store import ControlStore
from alpha_core import DataError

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


def test_daily_draft_command_and_native_entry_modules_are_gone() -> None:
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
