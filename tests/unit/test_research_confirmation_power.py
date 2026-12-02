"""Prospective known-sigma power primitives."""

from __future__ import annotations

from collections.abc import Callable

import pytest

from alpha_core import DataError
from alpha_research import (
    projected_confirmation_power,
    required_observations_known_sigma,
    simulate_prospective_power_known_sigma,
)


def test_known_sigma_sample_size_and_simulation_are_deterministic() -> None:
    required = required_observations_known_sigma(
        alternative_effect=0.03,
        minimum_effect=0.01,
        standard_deviation=0.08,
        alpha=0.05,
        target_power=0.90,
    )
    first = simulate_prospective_power_known_sigma(
        sample_size=required,
        alternative_effect=0.03,
        minimum_effect=0.01,
        standard_deviation=0.08,
        alpha=0.05,
        simulations=50_000,
        seed=7,
    )
    second = simulate_prospective_power_known_sigma(
        sample_size=required,
        alternative_effect=0.03,
        minimum_effect=0.01,
        standard_deviation=0.08,
        alpha=0.05,
        simulations=50_000,
        seed=7,
    )

    assert required >= 2
    assert first == second
    assert first.estimated_power >= 0.89
    assert first.monte_carlo_standard_error < 0.002


def test_power_inputs_fail_loud() -> None:
    with pytest.raises(DataError, match="greater than minimum_effect"):
        required_observations_known_sigma(0.01, 0.01, 0.08)
    with pytest.raises(DataError, match="simulations"):
        simulate_prospective_power_known_sigma(10, 0.03, 0.01, 0.08, simulations=0)


@pytest.mark.parametrize(
    "call",
    [
        lambda: required_observations_known_sigma(float("nan"), 0.01, 0.08),
        lambda: required_observations_known_sigma(0.03, -0.01, 0.08),
        lambda: required_observations_known_sigma(0.03, 0.01, 0.0),
        lambda: required_observations_known_sigma(0.03, 0.01, 0.08, alpha=0.5),
        lambda: required_observations_known_sigma(0.03, 0.01, 0.08, target_power=0.5),
        lambda: simulate_prospective_power_known_sigma(1, 0.03, 0.01, 0.08),
        lambda: simulate_prospective_power_known_sigma(10, 0.03, 0.01, 0.08, seed=-1),
    ],
)
def test_additional_power_input_guards(call: Callable[[], object]) -> None:
    with pytest.raises(DataError):
        call()


def test_projected_confirmation_power_inverts_the_discovery_interval() -> None:
    """R6c (ADR-0026): one-shot D2 power projected from an admitted D1 estimate."""
    report = projected_confirmation_power(
        matched_estimate=0.014,
        ci_lower=0.012,
        ci_upper=0.016,
        confidence=0.95,
        sample_size=12,
        projected_sample_size=4,
        minimum_effect=0.005,
    )
    again = projected_confirmation_power(
        matched_estimate=0.014,
        ci_lower=0.012,
        ci_upper=0.016,
        confidence=0.95,
        sample_size=12,
        projected_sample_size=4,
        minimum_effect=0.005,
    )
    assert report == again  # deterministic under the protocol-frozen seed
    assert report.sample_size == 4
    assert report.seed == 7
    assert report.estimated_power >= 0.90


@pytest.mark.parametrize(
    ("override", "message"),
    [
        ({"ci_lower": 0.014, "ci_upper": 0.014}, "non-degenerate"),
        ({"confidence": 1.0}, "confidence"),
        ({"sample_size": 1}, "sample_size"),
        ({"matched_estimate": 0.004}, "greater than minimum_effect"),
        ({"matched_estimate": float("nan")}, "finite"),
    ],
)
def test_projected_confirmation_power_guards(override: dict[str, float], message: str) -> None:
    arguments: dict[str, float | int] = {
        "matched_estimate": 0.014,
        "ci_lower": 0.012,
        "ci_upper": 0.016,
        "confidence": 0.95,
        "sample_size": 12,
        "projected_sample_size": 4,
        "minimum_effect": 0.005,
    }
    arguments.update(override)
    with pytest.raises(DataError, match=message):
        projected_confirmation_power(**arguments)  # type: ignore[arg-type]
