"""Portable synthetic numerical/artifact checks; fixture lineage is not native authority."""

from __future__ import annotations

import copy
import json
import runpy
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

import pytest
from pydantic import TypeAdapter, ValidationError

from alpha_backtest.results import BacktestResult
from alpha_cli._native_rule_economics import fixed_costed_study, validate_costed_result
from alpha_core import DataError

ROOT = Path(__file__).parents[2]


@pytest.fixture(scope="module")
def canonical_economics() -> dict[str, Any]:
    # Exactly the existing pure canonical-engine wrapper: two roles, seven synthetic bars.
    # This imports no native owner/profile and issues no admission, receipt or observation.
    namespace = runpy.run_path(str(ROOT / "workers/rdagent/costed_probe.py"))
    execute = cast(Callable[[dict[str, object]], dict[str, Any]], namespace["execute"])
    return execute(fixed_costed_study().to_dict())


def test_canonical_fixture_matches_independent_fill_and_cash_references(
    canonical_economics: dict[str, Any],
) -> None:
    baseline, control = canonical_economics["baseline"], canonical_economics["control"]
    assert [(f["ts"], f["side"], f["quantity"], f["price"]) for f in baseline["fill_trace"]] == [
        ("2000-01-04T00:00:00+00:00", "BUY", 100.0, 10.10),
        ("2000-01-05T00:00:00+00:00", "SELL", 100.0, 15.84),
        ("2000-01-06T00:00:00+00:00", "BUY", 75.0, 8.08),
        ("2000-01-07T00:00:00+00:00", "SELL", 75.0, 7.92),
    ]
    # Four independently specified fills, 10bps fees and 100bps slippage, no terminal fill.
    assert baseline["equity_curve"][-1][1] == 12558.21
    assert control["fill_trace"] == []
    assert all(row[1] == 12000.0 for row in control["equity_curve"])
    before = copy.deepcopy(canonical_economics)
    assert validate_costed_result(canonical_economics) == before
    assert canonical_economics == before
    assert canonical_economics["scientific_acceptance"] == "not_admitted"
    assert canonical_economics["real_market_evidence"] is False


@pytest.mark.parametrize(
    "mutation",
    [
        "shape",
        "authority",
        "outcome",
        "real_market",
        "baseline",
        "fills",
        "fill_side",
        "orders",
        "final_cash",
        "control_curve",
        "bool_control_count",
    ],
)
def test_costed_validator_rejects_discriminating_mutations_without_repair(
    canonical_economics: dict[str, Any],
    mutation: str,
) -> None:
    value = copy.deepcopy(canonical_economics)
    if mutation == "shape":
        value["extra"] = "unapproved"
    elif mutation == "authority":
        value["scientific_acceptance"] = "accepted"
    elif mutation == "outcome":
        value["outcome"] = "SUPPORTED"
    elif mutation == "real_market":
        value["real_market_evidence"] = True
    elif mutation == "baseline":
        value["baseline"] = None
    elif mutation == "fills":
        value["baseline"]["fill_trace"] = []
    elif mutation == "fill_side":
        value["baseline"]["fill_trace"][0]["side"] = "SELL"
    elif mutation == "orders":
        value["baseline"]["orders"] = 3
    elif mutation == "final_cash":
        value["baseline"]["equity_curve"][-1][1] += 1
    elif mutation == "control_curve":
        value["control"]["equity_curve"][1][1] += 1
    else:
        assert mutation == "bool_control_count"
        value["control"]["fills"] = False
    before = copy.deepcopy(value)
    with pytest.raises(DataError):
        validate_costed_result(value)
    assert value == before


@pytest.mark.parametrize("role", ["baseline", "control"])
@pytest.mark.parametrize("field", ["fills", "orders", "rejected"])
def test_costed_counts_require_integers_even_when_numeric_values_match(
    canonical_economics: dict[str, Any],
    role: str,
    field: str,
) -> None:
    value = copy.deepcopy(canonical_economics)
    value[role][field] = float(value[role][field])
    before = copy.deepcopy(value)
    with pytest.raises(DataError, match="accounting"):
        validate_costed_result(value)
    assert value == before


@pytest.mark.parametrize("field", ["sequence_id", "order_sequence_id"])
@pytest.mark.parametrize("value", [True, 1.0])
def test_fill_identifiers_require_exact_integers(
    canonical_economics: dict[str, Any],
    field: str,
    value: object,
) -> None:
    result = copy.deepcopy(canonical_economics)
    result["baseline"]["fill_trace"][0][field] = value
    with pytest.raises(DataError, match="fill"):
        validate_costed_result(result)


def test_control_without_fill_trace_is_a_typed_rejection(
    canonical_economics: dict[str, Any],
) -> None:
    result = copy.deepcopy(canonical_economics)
    del result["control"]["fill_trace"]
    with pytest.raises(DataError, match="flat control"):
        validate_costed_result(result)


@pytest.mark.parametrize(
    ("mutation", "message"),
    [
        ("schema", "scientific authority"),
        ("control_not_object", "requires baseline and control"),
        ("fill_not_object", "canonical fill differs"),
        ("rejected_nonzero", "baseline accounting"),
        ("curve_length", "baseline accounting"),
        ("curve_time_not_text", "baseline accounting"),
        ("bool_equity", "baseline accounting"),
        ("trades_length", "baseline accounting"),
        ("trades_not_list", "baseline accounting"),
        ("control_fill_trace", "flat control"),
    ],
)
def test_each_costed_guard_rejects_its_own_defect(
    canonical_economics: dict[str, Any],
    mutation: str,
    message: str,
) -> None:
    # Each mutant is caught only by the named guard, so removing that guard is detected.
    value = copy.deepcopy(canonical_economics)
    baseline = value["baseline"]
    if mutation == "schema":
        value["schema"] = "SyntheticCostedReplayResultV0"
    elif mutation == "control_not_object":
        value["control"] = None
    elif mutation == "fill_not_object":
        baseline["fill_trace"][0] = None
    elif mutation == "rejected_nonzero":
        baseline["rejected"] = 1
    elif mutation == "curve_length":
        baseline["equity_curve"].pop(0)
    elif mutation == "curve_time_not_text":
        baseline["equity_curve"][0][0] = 946771200
    elif mutation == "bool_equity":
        baseline["equity_curve"][0][1] = True
    elif mutation == "trades_length":
        baseline["trades"].pop()
    elif mutation == "trades_not_list":
        baseline["trades"] = dict(enumerate(baseline["trades"]))
    else:
        assert mutation == "control_fill_trace"
        value["control"]["fill_trace"] = copy.deepcopy(baseline["fill_trace"][:1])
    before = copy.deepcopy(value)
    with pytest.raises(DataError, match=message):
        validate_costed_result(value)
    assert value == before


@pytest.mark.parametrize(
    ("role", "mutation"),
    [
        ("baseline", "curve_time_not_datetime"),
        ("baseline", "trades_not_objects"),
        ("baseline", "trade_missing_field"),
        ("baseline", "order_trace_malformed"),
        ("control", "decision_trace_malformed"),
    ],
)
def test_costed_validator_rejects_results_the_backtest_reader_cannot_parse(
    canonical_economics: dict[str, Any],
    role: str,
    mutation: str,
) -> None:
    value = copy.deepcopy(canonical_economics)
    result = value[role]
    if mutation == "curve_time_not_datetime":
        result["equity_curve"][0][0] = "not-a-session-time"
    elif mutation == "trades_not_objects":
        result["trades"] = [1, 2]
    elif mutation == "trade_missing_field":
        del result["trades"][0]["exit_price"]
    elif mutation == "order_trace_malformed":
        result["order_trace"] = [1]
    else:
        assert mutation == "decision_trace_malformed"
        result["decision_trace"] = "not-a-trace"
    # The projection reader parses every role as a BacktestResult and rejects this mutant.
    with pytest.raises(ValidationError):
        TypeAdapter(BacktestResult).validate_python(result)
    before = copy.deepcopy(value)
    with pytest.raises(DataError, match=f"costed {role} result does not match"):
        validate_costed_result(value)
    assert value == before


@pytest.mark.parametrize("role", ["baseline", "control"])
@pytest.mark.parametrize(
    "row", [None, [], ["2000-01-02T00:00:00+00:00"], ["2000-01-02T00:00:00+00:00", float("nan")]]
)
def test_malformed_curve_rows_are_typed_rejections(
    canonical_economics: dict[str, Any],
    role: str,
    row: object,
) -> None:
    result = copy.deepcopy(canonical_economics)
    result[role]["equity_curve"][0] = row
    before = json.dumps(result, sort_keys=True)
    with pytest.raises(DataError, match="accounting"):
        validate_costed_result(result)
    assert json.dumps(result, sort_keys=True) == before


@pytest.mark.parametrize(
    ("role", "field"), [("baseline", "rejected"), ("control", "orders"), ("control", "rejected")]
)
def test_boolean_zero_counts_are_not_integers(
    canonical_economics: dict[str, Any],
    role: str,
    field: str,
) -> None:
    result = copy.deepcopy(canonical_economics)
    result[role][field] = False
    with pytest.raises(DataError, match="accounting"):
        validate_costed_result(result)


@pytest.mark.parametrize("role", ["baseline", "control"])
def test_oversized_equity_integer_is_a_typed_rejection(
    canonical_economics: dict[str, Any],
    role: str,
) -> None:
    result = copy.deepcopy(canonical_economics)
    result[role]["equity_curve"][0][1] = 10**400
    before = copy.deepcopy(result)
    with pytest.raises(DataError, match="accounting"):
        validate_costed_result(result)
    assert result == before
