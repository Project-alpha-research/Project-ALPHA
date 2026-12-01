from copy import deepcopy
from typing import Any

import pytest

from alpha_cli.research_analysis_plan import (
    default_analysis_plan,
    default_analysis_plan_v2,
    validate_analysis_plan,
    validate_new_exploration_plan,
)
from alpha_core import DataError


def _family(plan: dict[str, Any], family_id: str) -> dict[str, Any]:
    return next(entry for entry in plan["families"] if entry["family"] == family_id)


def test_v2_resolves_defaults_without_mutating_input() -> None:
    plan = default_analysis_plan_v2(horizon_bars=4)
    _family(plan, "temporal_stability")["grid"] = {}
    original = deepcopy(plan)
    resolved = validate_analysis_plan(plan, max_grid_cells=64)
    assert resolved["schema"] == "ResearchAnalysisPlanV2"
    assert _family(resolved, "temporal_stability")["grid"] == {"n_periods": [2]}
    assert plan == original


@pytest.mark.parametrize(
    "grid",
    [
        {"typo": [4]},
        {"horizon_bars": [1.5]},
        {"horizon_bars": [True]},
        {"horizon_bars": [0]},
        {"horizon_bars": [1, 1]},
    ],
)
def test_v2_rejects_invalid_or_duplicate_axes(grid: object) -> None:
    plan = default_analysis_plan_v2(horizon_bars=4)
    _family(plan, "event_study")["grid"] = grid
    with pytest.raises(DataError):
        validate_analysis_plan(plan, max_grid_cells=64)


def test_legacy_plan_retains_permissive_historical_semantics() -> None:
    plan = default_analysis_plan(horizon_bars=4)
    plan["families"][0]["grid"] = {"historical_unused_axis": [1.5]}
    assert validate_analysis_plan(plan, max_grid_cells=64) == plan


def test_rank_ic_cannot_claim_ignored_parameter_trials() -> None:
    plan = default_analysis_plan_v2(horizon_bars=4)
    _family(plan, "conditional_returns").update(
        family="rank_ic", multiplicity="diagnostic", grid={"horizon_bars": [2, 4]}
    )
    with pytest.raises(DataError, match="unsupported.*horizon_bars"):
        validate_analysis_plan(plan, max_grid_cells=64)


def test_new_approval_requires_resolved_v2_but_historical_validation_does_not() -> None:
    legacy = default_analysis_plan(horizon_bars=4)
    with pytest.raises(DataError, match="requires ResearchAnalysisPlanV2"):
        validate_new_exploration_plan(legacy, max_grid_cells=64)
    assert validate_analysis_plan(legacy, max_grid_cells=64) == legacy
    current = default_analysis_plan_v2(horizon_bars=4)
    validate_new_exploration_plan(current, max_grid_cells=64)
    _family(current, "temporal_stability")["grid"] = {}
    with pytest.raises(DataError, match="freeze resolved defaults"):
        validate_new_exploration_plan(current, max_grid_cells=64)


@pytest.mark.parametrize("mutation", ["role_swap", "primary_grid", "false_holm"])
def test_v2_rejects_roles_and_primary_cells_the_runner_cannot_honor(mutation: str) -> None:
    plan = default_analysis_plan_v2(horizon_bars=4)
    if mutation == "role_swap":
        _family(plan, "event_study")["multiplicity"] = "secondary_holm"
        _family(plan, "conditional_returns")["multiplicity"] = "primary"
    elif mutation == "primary_grid":
        _family(plan, "event_study")["grid"]["horizon_bars"] = [1, 4]
    else:
        _family(plan, "temporal_stability")["multiplicity"] = "secondary_holm"
    legacy = {**deepcopy(plan), "schema": "ResearchAnalysisPlanV1"}
    for entry in legacy["families"]:
        if entry["multiplicity"] in {"robustness", "diagnostic"}:
            entry["multiplicity"] = "secondary_holm"
    assert validate_analysis_plan(legacy, max_grid_cells=64) == legacy
    with pytest.raises(DataError, match="role|one prespecified"):
        validate_analysis_plan(plan, max_grid_cells=64)


def test_v2_catalog_roles_match_executable_descriptors() -> None:
    from alpha_cli.research_analysis_plan import ANALYSIS_FAMILIES, analysis_family_catalog

    catalog = {entry["id"]: entry for entry in analysis_family_catalog()}
    assert catalog["event_study"]["multiplicity"] == ["primary"]
    assert catalog["event_study"]["primary_grid_cells"] == 1
    for name, descriptor in ANALYSIS_FAMILIES.items():
        assert catalog[name]["multiplicity"] == [descriptor.finding_role]
        assert catalog[name]["finding_role"] == descriptor.finding_role
