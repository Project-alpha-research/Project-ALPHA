"""Fail-loud error paths of the D1 analysis modules and the analysis plan (spec §9, ADR-0025).

Every branch here is a fail-closed guarantee: malformed inputs must raise typed
``DataError``s — never degrade to silent defaults.
"""

from __future__ import annotations

import json

import pytest

from alpha_cli.research_analysis_plan import default_analysis_plan, validate_analysis_plan
from alpha_core import DataError
from alpha_research import (
    conditional_return_summary,
    difference_in_means,
    leadlag_profile,
    leakage_diagnostic,
    quantile_breakdown,
    rank_ic,
    rolling_rank_ic,
    subsample_consistency,
)

# --- pure D1 analysis modules -------------------------------------------------------------


def test_pure_modules_reject_malformed_inputs() -> None:
    with pytest.raises(DataError, match="one-dimensional"):
        rank_ic([[1.0, 2.0], [3.0, 4.0]], [[1.0, 2.0], [3.0, 4.0]])  # type: ignore[list-item]
    with pytest.raises(DataError, match="finite"):
        rank_ic([1.0, float("nan"), 2.0], [1.0, 2.0, 3.0])
    with pytest.raises(DataError, match="share one length"):
        rank_ic([1.0, 2.0, 3.0], [1.0, 2.0])
    with pytest.raises(DataError, match="at least three"):
        rank_ic([1.0, 2.0], [1.0, 2.0])
    with pytest.raises(DataError, match="window must be an integer"):
        rolling_rank_ic([1.0, 2.0, 3.0], [1.0, 2.0, 3.0], window=2)
    with pytest.raises(DataError, match="share one length"):
        rolling_rank_ic([1.0, 2.0, 3.0], [1.0, 2.0], window=3)
    with pytest.raises(DataError, match="at least one group"):
        conditional_return_summary({})
    with pytest.raises(DataError, match="zero pooled variance"):
        difference_in_means([1.0, 1.0], [1.0, 1.0])
    with pytest.raises(DataError, match="share one length"):
        quantile_breakdown([1.0, 2.0, 3.0], [1.0, 2.0], quantiles=2)
    with pytest.raises(DataError, match="needs at least"):
        quantile_breakdown([1.0, 2.0], [1.0, 2.0], quantiles=3)
    with pytest.raises(DataError, match="max_lag must be a positive integer"):
        leadlag_profile([1.0, 2.0, 3.0], [1.0, 2.0, 3.0], max_lag=0)
    with pytest.raises(DataError, match="share one length"):
        leadlag_profile([1.0, 2.0, 3.0], [1.0, 2.0], max_lag=1)
    with pytest.raises(DataError, match="fewer than three pairs"):
        leadlag_profile([1.0, 2.0, 3.0], [1.0, 2.0, 3.0], max_lag=1)
    with pytest.raises(DataError, match="non-empty lead-lag profile"):
        leakage_diagnostic([])
    with pytest.raises(DataError, match="n_splits >= 2"):
        subsample_consistency([1.0, 2.0, 3.0, 4.0], n_splits=1)


# --- analysis-plan validation -------------------------------------------------------------


def test_analysis_plan_rejects_malformed_shapes() -> None:
    plan = default_analysis_plan(horizon_bars=4)
    with pytest.raises(DataError, match="positive grid-cell budget"):
        validate_analysis_plan(plan, max_grid_cells=0)
    with pytest.raises(DataError, match="unsupported fields"):
        validate_analysis_plan({**plan, "extra": 1}, max_grid_cells=64)
    bad_grid = json.loads(json.dumps(plan))
    bad_grid["families"][0]["grid"] = []
    with pytest.raises(DataError, match="JSON object of axes"):
        validate_analysis_plan(bad_grid, max_grid_cells=64)
    bad_multiplicity = json.loads(json.dumps(plan))
    bad_multiplicity["families"][1]["multiplicity"] = "bonferroni"
    with pytest.raises(DataError, match="multiplicity must be one of"):
        validate_analysis_plan(bad_multiplicity, max_grid_cells=64)
    with pytest.raises(DataError, match="positive integer horizon"):
        default_analysis_plan(horizon_bars=0)
