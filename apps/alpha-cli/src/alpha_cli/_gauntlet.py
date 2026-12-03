"""The validation gauntlet orchestration — the heart of ``alpha validate``.

The CLI is the only layer the import DAG lets compose the engine with the gauntlet, so this is where
the two-tier randomized-price null, the walk-forward OOS evaluation, and the block-bootstrap BCa CIs
are wired together into a single ``GauntletReport``. Every stochastic gate draws an independent
child seed from one master seed, so the result is reproducible and order-independent (spec §11.4).
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from importlib.metadata import version
from typing import TYPE_CHECKING, Any

import numpy as np

from alpha_cli._runner import (
    OOSResult,
    RunSpec,
    fresh_oos_execution,
)
from alpha_cli._seeds import semantic_seeds
from alpha_cli._strategies import surrogate_for
from alpha_cli._surrogate import Surrogate
from alpha_cli._synth import bar_permutation_null, full_engine_null
from alpha_cli.spine.deflation import (
    DEFLATION_RULE,
    FLOOR_BELOW,
    TrialFamily,
    family_deflation,
)
from alpha_core import Bar, CorporateAction, DataError
from alpha_validation import (
    CISummary,
    ConfidenceInterval,
    CPCVSummary,
    DSRSummary,
    FloatArray,
    GauntletReport,
    NullResult,
    NullSummary,
    RunMetadata,
    Statistic,
    VerdictSummary,
    annualized_volatility,
    block_bootstrap_ci,
    build_outcomes,
    cagr,
    combinatorial_purged_splits,
    deflated_sharpe,
    expected_shortfall,
    grade_verdict,
    max_drawdown,
    parametric_price_null,
    randomized_price_null,
    risk_of_ruin,
    sharpe_ratio,
    to_returns,
    value_at_risk,
    walk_forward_splits,
)

if TYPE_CHECKING:
    from alpha_backtest.results import BacktestResult

_RUIN_PATHS = 1000  # stationary-bootstrap paths behind the risk-of-ruin estimate
_RUIN_DRAWDOWN = 0.5  # "ruin" = a 50% peak-to-trough loss of the OOS equity


@dataclass(frozen=True)
class GauntletParams:
    """Knobs for one gauntlet run that are not part of the backtest ``RunSpec``."""

    seed: int | None = 7
    tier1_paths: int = 1000
    tier2_paths: int = 64
    tier3_paths: int = 64  # Tier-3 bar-permutation paths (walk-forward MCPT, OOS window only)
    n_resamples: int = 2000
    mean_block: float = 5.0
    threshold: float = 0.95
    confidence: float = 0.95
    dsr_threshold: float = 0.95  # deflated-Sharpe pass bar (P(true SR > deflation benchmark))
    cpcv_groups: int = 6  # CPCV partition count over the OOS stream
    cpcv_test_groups: int = 2  # groups held out per CPCV fold
    null_model: str = "bootstrap"  # Tier-1 null: "bootstrap" | "student_t" | "garch"
    max_workers: int | None = None
    # Tier-1 convention-divergence tolerance (annualized Sharpe units): when the close-fill and
    # t+1-open-fill scores of the SAME surrogate weights differ by more than this on the observed
    # OOS window, a Tier-1 FAIL with a Tier-2 PASS is demoted to advisory (flagged, not vetoing) -
    # the fail is a documented fidelity artifact of the close-fill convention for high-turnover
    # signals, not evidence against the strategy. 0.25 sits between the near-zero divergence of
    # low-turnover strategies (~0.03-0.09 measured) and the regime where the sign flips (~0.4+).
    tier1_divergence_tol: float = 0.25
    # Tier-2 policy for model-backed strategies (kronos): "replay" reruns the engine with the
    # observed signal cache (cheap, tests execution + timing); "model" re-derives forecasts on
    # every synthetic path (honest but ~n_paths x the model cost). Ordinary strategies always
    # recompute their signals in-engine, so only "replay" is meaningful for them.
    tier2_mode: str = "replay"


@dataclass(frozen=True)
class GauntletOutput:
    """Everything the CLI needs to persist a run: the report + the arrays/trade log behind it."""

    report: GauntletReport
    oos: OOSResult
    result: BacktestResult
    # raw per-path null statistics behind the three NullSummary tiers (finite by construction —
    # the generators fail loud on non-finite paths; empty when a degenerate OOS drew no null).
    # Persisted by the CLI as nulls.parquet next to the manifest.
    tier1_null: FloatArray
    tier2_null: FloatArray
    tier3_null: FloatArray


def run_gauntlet(
    bars: Sequence[Bar],
    spec: RunSpec,
    params: GauntletParams,
    *,
    run_id: str,
    snapshot_id: str | None,
    dividends: Sequence[CorporateAction] = (),
    tier2_spec_for_path: Callable[[list[Bar]], RunSpec] | None = None,
    trial_sharpes: Sequence[float] | None = None,
    trial_family: TrialFamily | None = None,
) -> GauntletOutput:
    """Run the full gauntlet over ``bars`` and assemble the ``GauntletReport``."""
    seed = _checked_seed(spec, params, tier2_spec_for_path)
    ppy = spec.periods_per_year
    oos, result = fresh_oos_execution(bars, spec, dividends=dividends)
    oos_metrics = _oos_metrics(oos, ppy)

    seeds = semantic_seeds(
        seed,
        (
            "validation.tier1_null",
            "validation.tier2_null",
            "validation.bar_permutation_wf",
            "validation.sharpe_ci",
            "validation.cagr_ci",
            "validation.risk_of_ruin",
        ),
    )

    # Risk-of-ruin is undefined on a flat OOS (no path to draw down); leave it NaN there so the
    # Verdict's risk dimension fails rather than reading a spurious 0.0 "no ruin".
    oos_metrics["risk_of_ruin"] = (
        risk_of_ruin(
            oos.oos_returns,
            ruin_drawdown=_RUIN_DRAWDOWN,
            n_paths=_RUIN_PATHS,
            mean_block=params.mean_block,
            seed=seeds["validation.risk_of_ruin"],
        )
        if _has_variance(oos.oos_returns)
        else math.nan
    )

    if not _has_variance(oos.oos_returns):
        # A flat / zero-variance OOS (e.g. a long-flat strategy whose only signals are disallowed
        # shorts) has no measurable risk-adjusted edge: the headline Sharpe is undefined and ranking
        # it against a null or bootstrapping it is meaningless. Fail gracefully — degenerate gates,
        # overall FAIL — instead of letting an undefined-Sharpe error abort the run.
        nulls = (
            _degenerate_null("returns_level"),
            _degenerate_null("full_engine"),
            _degenerate_null("bar_permutation"),
        )
        tier1_null = np.array([], dtype=np.float64)  # no null was drawn — nothing to persist
        tier2_null = np.array([], dtype=np.float64)
        tier3_null = np.array([], dtype=np.float64)
        cis = (
            _degenerate_ci("sharpe", params.confidence),
            _degenerate_ci("cagr", params.confidence),
        )
        dsr = _degenerate_dsr(params.dsr_threshold, trial_family, trial_sharpes)
        cpcv = _degenerate_cpcv()
    else:
        safe_sharpe = safe_sharpe_statistic(ppy)
        nulls, tier1_null, tier2_null, tier3_null = _null_gates(
            bars,
            spec,
            params,
            oos,
            oos_metrics["sharpe"],
            seeds,
            dividends,
            tier2_spec_for_path,
            safe_sharpe,
        )

        # Block-bootstrap BCa CIs on the OOS returns (cagr from the resampled equity path). The
        # safe Sharpe treats a zero-variance resample as 0.0 so a sparse OOS can't abort the CI.
        sharpe_ci = block_bootstrap_ci(
            oos.oos_returns,
            safe_sharpe,
            confidence=params.confidence,
            n_resamples=params.n_resamples,
            mean_block=params.mean_block,
            seed=seeds["validation.sharpe_ci"],
        )
        cagr_ci = block_bootstrap_ci(
            oos.oos_returns,
            lambda r: cagr(np.concatenate(([1.0], np.cumprod(1.0 + r))), periods_per_year=ppy),
            confidence=params.confidence,
            n_resamples=params.n_resamples,
            mean_block=params.mean_block,
            seed=seeds["validation.cagr_ci"],
        )
        cis = (_ci_summary("sharpe", sharpe_ci), _ci_summary("cagr", cagr_ci))

        # Deflated Sharpe of the OOS stream: one trial, or the ledger family (spine.deflation).
        dsr = _dsr_summary(oos.oos_returns, params.dsr_threshold, trial_sharpes, trial_family)
        cpcv = _cpcv_summary(oos.oos_returns, params, ppy)

    outcomes = build_outcomes(oos_metrics=oos_metrics, nulls=nulls, cis=cis, dsr=dsr, cpcv=cpcv)
    verdict = _verdict_summary(oos_metrics, nulls, cis, dsr, cpcv, n_oos=int(oos.oos_returns.size))
    report = GauntletReport(
        metadata=_metadata(run_id, bars, spec, params, snapshot_id),
        oos_metrics=oos_metrics,
        folds=oos.folds,
        nulls=nulls,
        cis=cis,
        outcomes=outcomes,
        passed=all(o.passed for o in outcomes),
        dsr=dsr,
        cpcv=cpcv,
        verdict=verdict,
    )
    return GauntletOutput(
        report=report,
        oos=oos,
        result=result,
        tier1_null=tier1_null,
        tier2_null=tier2_null,
        tier3_null=tier3_null,
    )


def _checked_seed(
    spec: RunSpec,
    params: GauntletParams,
    tier2_spec_for_path: Callable[[list[Bar]], RunSpec] | None,
) -> int:
    """Refuse the knobs the gauntlet cannot honour; return the explicit master seed."""
    # Validate the Tier-1 null choice up front with the full accepted set (the deeper parametric
    # check only knows student_t/garch and would omit the default, "bootstrap").
    if params.null_model not in ("bootstrap", "student_t", "garch"):
        raise DataError(
            f"unknown null model {params.null_model!r}; known: 'bootstrap', 'student_t', 'garch'"
        )
    if spec.size_on_equity or spec.halt_drawdown is not None:
        raise DataError(
            "size_on_equity / halt_drawdown are not supported by the gauntlet: the Tier-1 "
            "returns-level surrogate cannot model equity-path-dependent sizing, so its null "
            "would be silently unfaithful. Use them on plain backtests, portfolios, and "
            "prop-firm runs."
        )
    if params.seed is None:
        # SeedSequence(None) draws OS entropy: the run would be irreproducible while the manifest
        # still records a seed - a silent violation of the determinism contract (spec 11.4).
        raise DataError("gauntlet seed must be an explicit integer for reproducibility, got None")
    if params.tier2_mode not in ("replay", "model"):
        raise DataError(f"unknown tier2 mode {params.tier2_mode!r}; known: 'replay', 'model'")
    if params.tier2_mode == "model" and tier2_spec_for_path is None:
        raise DataError("tier2_mode='model' needs a per-path spec builder (kronos only)")
    return params.seed


def _null_gates(
    bars: Sequence[Bar],
    spec: RunSpec,
    params: GauntletParams,
    oos: OOSResult,
    observed: float,
    seeds: dict[str, int],
    dividends: Sequence[CorporateAction],
    tier2_spec_for_path: Callable[[list[Bar]], RunSpec] | None,
    safe_sharpe: Statistic,
) -> tuple[tuple[NullSummary, NullSummary, NullSummary], FloatArray, FloatArray, FloatArray]:
    """The three null tiers: their summaries and their raw per-path statistics."""
    ppy = spec.periods_per_year
    # Tier 1 — cheap returns-level null: the strategy's surrogate on synthetic return paths.
    # "bootstrap" resamples observed returns; "student_t"/"garch" draw fat-tailed paths.
    # The statistic is scored on the walk-forward OOS index window (not the full sample), so
    # Tier-1's observed measures the same window as Tier-2 and every other gate.
    price_returns = to_returns(np.array([b.close for b in bars], dtype=np.float64))
    surrogate = surrogate_for(spec)
    oos_idx = _oos_return_indices(price_returns.size, spec)
    oos_stat = _windowed(safe_sharpe, oos_idx)
    if params.null_model == "bootstrap":
        tier1 = randomized_price_null(
            price_returns,
            surrogate,
            statistic=oos_stat,
            n_paths=params.tier1_paths,
            block=params.mean_block,
            threshold=params.threshold,
            periods_per_year=ppy,
            seed=seeds["validation.tier1_null"],
        )
    else:
        tier1 = parametric_price_null(
            price_returns,
            surrogate,
            model=params.null_model,
            statistic=oos_stat,
            n_paths=params.tier1_paths,
            threshold=params.threshold,
            periods_per_year=ppy,
            seed=seeds["validation.tier1_null"],
        )
    tier2, tier3 = _engine_nulls(
        bars, spec, params, oos, observed, seeds, dividends, tier2_spec_for_path
    )
    divergence = _convention_divergence(bars, price_returns, surrogate, oos_idx, safe_sharpe)
    nulls = (
        _tier1_summary(
            tier1,
            tier2_passed=tier2.passed,
            divergence=divergence,
            tolerance=params.tier1_divergence_tol,
        ),
        _null_summary("full_engine", tier2),
        _null_summary("bar_permutation", tier3),
    )
    return nulls, tier1.null, tier2.null, tier3.null


def _engine_nulls(
    bars: Sequence[Bar],
    spec: RunSpec,
    params: GauntletParams,
    oos: OOSResult,
    observed: float,
    seeds: dict[str, int],
    dividends: Sequence[CorporateAction],
    tier2_spec_for_path: Callable[[list[Bar]], RunSpec] | None,
) -> tuple[NullResult, NullResult]:
    """Tiers 2 and 3, which both rerun the real engine."""
    # Tier 2 — full-engine faithfulness check, observed = the engine's walk-forward OOS Sharpe.
    tier2 = full_engine_null(
        bars,
        observed=observed,
        spec=spec,
        n_paths=params.tier2_paths,
        mean_block=params.mean_block,
        threshold=params.threshold,
        seed=seeds["validation.tier2_null"],
        max_workers=params.max_workers,
        dividends=dividends,
        spec_for_path=tier2_spec_for_path if params.tier2_mode == "model" else None,
    )
    # Tier 3 — walk-forward bar-permutation null (Masters 2018 ch. 7 / neurotrader888/mcpt):
    # every bar from the first scored OOS bar on is permuted (the decision bar before it and
    # all priming history stay byte-identical), the fixed rules re-run in the real engine, and
    # the observed OOS Sharpe is ranked against the permuted-window distribution.
    tier3 = bar_permutation_null(
        bars,
        observed=observed,
        spec=spec,
        n_paths=params.tier3_paths,
        start_index=oos.folds[0].test_start - 1,
        threshold=params.threshold,
        seed=seeds["validation.bar_permutation_wf"],
        max_workers=params.max_workers,
        dividends=dividends,
        spec_for_path=tier2_spec_for_path if params.tier2_mode == "model" else None,
    )
    return tier2, tier3


def _verdict_summary(
    oos_metrics: dict[str, float],
    nulls: Sequence[NullSummary],
    cis: Sequence[CISummary],
    dsr: DSRSummary,
    cpcv: CPCVSummary,
    *,
    n_oos: int,
) -> VerdictSummary:
    """Grade the run A-F from the computed gates (robustness = the four pass/fail checks)."""
    sharpe_ci = next((c for c in cis if c.metric == "sharpe"), None)
    return grade_verdict(
        oos_sharpe=oos_metrics.get("sharpe", math.nan),
        null_tiers_passed=len(nulls) > 0 and all(n.passed for n in nulls),
        dsr_passed=dsr.passed,
        cpcv_passed=cpcv.passed,
        ci_lower_positive=sharpe_ci is not None and sharpe_ci.lower > 0.0,
        max_drawdown=oos_metrics.get("max_drawdown", math.nan),
        risk_of_ruin=oos_metrics.get("risk_of_ruin", math.nan),
        n_oos=n_oos,
    )


def _oos_return_indices(n_returns: int, spec: RunSpec) -> np.ndarray:
    """Concatenated walk-forward test-window indices over a length-``n_returns`` return series.

    The engine's equity curve has one point per session, so its return count equals the
    close-to-close return count — the same walk-forward geometry tiles both, letting Tier-1 score
    the surrogate on the same OOS window the engine gates use.
    """
    splits = walk_forward_splits(
        n_returns,
        train_size=spec.train_size,
        test_size=spec.test_size,
        embargo=spec.embargo,
        anchored=spec.anchored,
    )
    return np.concatenate([np.arange(sp.test.start, sp.test.stop) for sp in splits])


def _windowed(statistic: Statistic, idx: np.ndarray) -> Statistic:
    """A statistic evaluated on ``returns[idx]`` (the OOS window) of a full-length series."""

    def stat(returns: FloatArray) -> float:
        return statistic(returns[idx])

    return stat


def _convention_divergence(
    bars: Sequence[Bar],
    price_returns: FloatArray,
    surrogate: Surrogate,
    oos_idx: np.ndarray,
    statistic: Statistic,
) -> float:
    """|close-fill − t+1-open-fill| score of the SAME Tier-1 weights on the observed OOS window.

    The surrogate credits weight ``w_t`` with the close-to-close move ``pr[t]``; the engine fills
    at the next open, so ``w_t`` earns ``O_{t+2}/O_{t+1} − 1``. The two differ by the overnight
    gap × the weight change — near zero for low-turnover strategies, structurally large for
    high-turnover ones (the documented Tier-1 crediting bias). Scoring both conventions on the
    real opens quantifies, per run, how much of a Tier-1 verdict is convention artifact.
    """
    weights, costs = surrogate.weights_and_costs(price_returns)
    opens = np.array([b.open for b in bars], dtype=np.float64)
    open_moves = opens[2:] / opens[1:-1] - 1.0  # decision t fills O_{t+1}, exits into O_{t+2}
    open_fill = weights[:-1] * open_moves - costs[:-1]
    close_fill = (weights * price_returns - costs)[:-1]
    idx = oos_idx[oos_idx < close_fill.size]
    if idx.size < 2:
        return 0.0  # window too short to score either convention
    return abs(statistic(close_fill[idx]) - statistic(open_fill[idx]))


def _tier1_summary(
    tier1: NullResult, *, tier2_passed: bool, divergence: float, tolerance: float
) -> NullSummary:
    """The returns_level summary, demoted to advisory when its FAIL is a convention artifact.

    A Tier-1 FAIL is flagged (reported, not vetoing) only when ALL of: Tier-1 failed, the
    faithful full-engine tier passed, and the measured convention divergence exceeds
    ``tolerance``. A Tier-2 fail is never rescued — the conservative AND-gate stands wherever
    the faithful tier agrees with Tier-1.
    """
    flagged = (not tier1.passed) and tier2_passed and divergence > tolerance
    return NullSummary(
        tier="returns_level",
        observed=tier1.observed,
        percentile=tier1.percentile,
        p_value=tier1.p_value,
        threshold=tier1.threshold,
        passed=tier1.passed,
        n_paths=tier1.n_paths,
        convention_divergence=divergence,
        flagged_low_fidelity=flagged,
    )


def _has_variance(returns: FloatArray) -> bool:
    """True when there are >= 2 returns with non-zero dispersion (a Sharpe is well defined)."""
    return bool(returns.size >= 2 and float(np.std(returns, ddof=1)) > 0.0)


def safe_sharpe_statistic(periods_per_year: int) -> Statistic:
    """A Sharpe statistic that scores a zero-variance resample as 0.0 instead of raising.

    Used for the bootstrap CI + Tier-1 null so a sparse (mostly-flat) OOS — where individual block
    resamples can land all-identical — yields a finite distribution rather than aborting the run. A
    flat resample has no excess return per unit risk, so 0.0 is the natural convention here.
    """

    def stat(returns: FloatArray) -> float:
        if not _has_variance(returns):
            return 0.0
        return sharpe_ratio(returns, periods_per_year=periods_per_year)

    return stat


def _degenerate_null(tier: str) -> NullSummary:
    """A not-passed null tier for when the real OOS is flat (no statistic to rank)."""
    return NullSummary(
        tier=tier,
        observed=math.nan,
        percentile=math.nan,
        p_value=math.nan,
        threshold=math.nan,
        passed=False,
        n_paths=0,
    )


def _degenerate_ci(metric: str, confidence: float) -> CISummary:
    """A NaN confidence interval for when the OOS is flat (the bootstrap is undefined)."""
    return CISummary(
        metric=metric, point=math.nan, lower=math.nan, upper=math.nan, confidence=confidence
    )


@dataclass(frozen=True)
class TrialDSRSummary(DSRSummary):
    """The gauntlet's DSR with the trial count's basis and the inputs that fixed it.

    ``prior_sharpes`` are the other counted trials' per-bar Sharpes (the ledger family's, plus a
    rule test's variants), this run's own excluded. With ``family_id``, ``family_count``,
    ``n_trials``, ``comparable_trials`` and ``repeats`` they let a re-run of the same run id
    reproduce the stored verdict instead of recounting a grown ledger; ``deflation_rule`` names
    the counting rule (it is not part of the run id).
    """

    trial_basis: str = "no ledger family: counted as one trial"
    reason: str | None = None
    family_id: str | None = None
    prior_sharpes: tuple[float, ...] = ()
    family_count: int | None = None
    comparable_trials: int | None = None
    repeats: int = 0
    spread_floored: bool = False
    deflation_rule: str = DEFLATION_RULE


def _trial_basis(family: TrialFamily | None, count: int, floored: bool) -> str:
    """Name, in plain words, where the count comes from and how it was adjusted."""
    if family is None:
        return "no ledger family: counted as one trial"
    text = f"ledger family {family.family_id}, {count} trial{'' if count == 1 else 's'}"
    if count > family.family_count:
        text += (
            " (the wider count of same-asset tests of any rule; the family alone has "
            f"{family.family_count})"
        )
    if family.repeats:
        plural = "" if family.repeats == 1 else "s"
        text += f", {family.repeats} repeat{plural} of earlier tests not counted"
    if floored:
        text += f", spread floored: fewer than {FLOOR_BELOW} comparable trials"
    return text


def _family_fields(family: TrialFamily | None, prior: tuple[float, ...]) -> dict[str, Any]:
    if family is None:
        return {}
    return {
        "family_id": family.family_id,
        "prior_sharpes": prior,
        "family_count": family.family_count,
        "comparable_trials": family.comparable,
        "repeats": family.repeats,
    }


def _dsr_summary(
    oos_returns: FloatArray,
    threshold: float,
    trial_sharpes: Sequence[float] | None = None,
    trial_family: TrialFamily | None = None,
) -> TrialDSRSummary:
    """Bailey & López de Prado (2014) through the public package functions.

    Without a ledger family, N = 1 and DSR = PSR. With one, this run's own per-bar Sharpe joins
    the family's prior Sharpes, N is the larger of the recorded count and the Sharpes available,
    and below ``FLOOR_BELOW`` comparable trials the cross-trial variance is floored at the
    sampling variance of this run's Sharpe estimate (a handful of trials cannot measure a spread
    smaller than the noise in one Sharpe).
    """
    res = deflated_sharpe(oos_returns, threshold=threshold)
    prior = tuple(float(value) for value in trial_sharpes or ()) if trial_family else ()
    value, sr0, reason, count, floored = res.dsr, res.expected_max_sharpe, None, 1, False
    if trial_family is not None:
        counted = family_deflation(oos_returns, prior, trial_family)
        floored, count = counted["spread_floored"], counted["n_trials_used"]
        value = counted["dsr"] if counted["dsr"] is not None else math.nan
        sr0 = (
            counted["expected_max_sharpe"]
            if counted["expected_max_sharpe"] is not None
            else math.nan
        )
        reason = counted["reasons"].get("dsr")
    return TrialDSRSummary(
        sharpe=res.sharpe,
        psr=res.psr,
        dsr=value,
        expected_max_sharpe=sr0,
        n_trials=count,
        threshold=res.threshold,
        passed=value >= threshold,
        trial_basis=_trial_basis(trial_family, count, floored),
        reason=reason,
        spread_floored=floored,
        **_family_fields(trial_family, prior),
    )


def _degenerate_dsr(
    threshold: float,
    family: TrialFamily | None = None,
    sharpes: Sequence[float] | None = None,
) -> TrialDSRSummary:
    """A not-passed DSR summary for a flat OOS (PSR/DSR undefined on zero variance)."""
    prior = tuple(float(value) for value in sharpes or ()) if family else ()
    count = max(family.count, len(prior)) if family else 1
    return TrialDSRSummary(
        sharpe=math.nan,
        psr=math.nan,
        dsr=math.nan,
        expected_max_sharpe=math.nan,
        n_trials=count,
        threshold=threshold,
        passed=False,
        trial_basis=_trial_basis(family, count, False),
        reason="zero-variance out-of-sample returns",
        **_family_fields(family, prior),
    )


def apply_trial_deflation(
    out: GauntletOutput, sharpes: Sequence[float], family: TrialFamily
) -> GauntletOutput:
    """Rebuild every verdict consumer before publication after sensitivity runs finish."""
    report = out.report
    if report.dsr is None or report.cpcv is None:
        raise DataError("family deflation requires the gauntlet's DSR and CPCV summaries")
    dsr = (
        _dsr_summary(out.oos.oos_returns, report.dsr.threshold, sharpes, family)
        if _has_variance(out.oos.oos_returns)
        else _degenerate_dsr(report.dsr.threshold, family, sharpes)
    )
    outcomes = build_outcomes(
        oos_metrics=report.oos_metrics,
        nulls=report.nulls,
        cis=report.cis,
        dsr=dsr,
        cpcv=report.cpcv,
    )
    verdict = _verdict_summary(
        dict(report.oos_metrics),
        report.nulls,
        report.cis,
        dsr,
        report.cpcv,
        n_oos=int(out.oos.oos_returns.size),
    )
    return replace(
        out,
        report=replace(
            report,
            dsr=dsr,
            outcomes=outcomes,
            passed=all(o.passed for o in outcomes),
            verdict=verdict,
        ),
    )


def _cpcv_summary(
    oos_returns: FloatArray, params: GauntletParams, periods_per_year: int
) -> CPCVSummary:
    """Distribution of OOS Sharpe across CPCV folds of the OOS stream (degenerate folds score 0)."""
    if oos_returns.size < params.cpcv_groups:
        return _degenerate_cpcv()  # too few OOS points to partition into groups
    splits = combinatorial_purged_splits(
        oos_returns.size,
        n_groups=params.cpcv_groups,
        n_test_groups=params.cpcv_test_groups,
        embargo=0,  # the OOS stream is already purged/embargoed at the walk-forward level
    )
    sharpes = np.array(
        [_fold_sharpe(oos_returns[sp.test], periods_per_year) for sp in splits], dtype=np.float64
    )
    mean = float(np.mean(sharpes))
    std = float(np.std(sharpes, ddof=1)) if sharpes.size >= 2 else 0.0
    return CPCVSummary(
        n_folds=int(sharpes.size),
        mean_sharpe=mean,
        std_sharpe=std,
        frac_positive=float(np.mean(sharpes > 0.0)),
        passed=mean > 0.0,
    )


def _fold_sharpe(slice_: FloatArray, periods_per_year: int) -> float:
    """Annualized Sharpe of one CPCV test slice; 0.0 for a degenerate (flat/short) slice."""
    if slice_.size >= 2 and float(np.std(slice_, ddof=1)) > 0.0:
        return sharpe_ratio(slice_, periods_per_year=periods_per_year)
    return 0.0


def _degenerate_cpcv() -> CPCVSummary:
    """A not-passed CPCV summary for when the OOS is flat or too short to partition."""
    return CPCVSummary(
        n_folds=0, mean_sharpe=math.nan, std_sharpe=math.nan, frac_positive=math.nan, passed=False
    )


def _oos_metrics(oos: OOSResult, periods_per_year: int) -> dict[str, float]:
    """Headline engine OOS metrics; NaN where a degenerate (flat) curve leaves one undefined.

    Risk-of-ruin is added later by ``run_gauntlet`` (it needs a child seed); VaR and expected
    shortfall are pure quantile statistics and computed here from the OOS return stream.
    """
    r, eq = oos.oos_returns, oos.oos_equity
    has_var = _has_variance(r)
    enough = r.size >= 2
    return {
        "sharpe": sharpe_ratio(r, periods_per_year=periods_per_year) if has_var else math.nan,
        "cagr": cagr(eq, periods_per_year=periods_per_year) if bool(np.all(eq > 0.0)) else math.nan,
        "annualized_vol": (
            annualized_volatility(r, periods_per_year=periods_per_year) if enough else math.nan
        ),
        "max_drawdown": max_drawdown(eq),
        "total_return": float(eq[-1] / eq[0] - 1.0),
        "value_at_risk": value_at_risk(r) if enough else math.nan,
        "expected_shortfall": expected_shortfall(r) if enough else math.nan,
    }


def _null_summary(tier: str, nr: NullResult) -> NullSummary:
    return NullSummary(
        tier=tier,
        observed=nr.observed,
        percentile=nr.percentile,
        p_value=nr.p_value,
        threshold=nr.threshold,
        passed=nr.passed,
        n_paths=nr.n_paths,
    )


def _ci_summary(metric: str, ci: ConfidenceInterval) -> CISummary:
    return CISummary(
        metric=metric, point=ci.point, lower=ci.lower, upper=ci.upper, confidence=ci.confidence
    )


def _metadata(
    run_id: str,
    bars: Sequence[Bar],
    spec: RunSpec,
    params: GauntletParams,
    snapshot_id: str | None,
) -> RunMetadata:
    return RunMetadata(
        run_id=run_id,
        symbol=bars[0].symbol,
        snapshot_id=snapshot_id,
        seed=params.seed if params.seed is not None else -1,
        periods_per_year=spec.periods_per_year,
        fee_bps=spec.fee_bps,
        slippage_bps=spec.slippage_bps,
        starting_cash=spec.starting_cash,
        lookback=spec.lookback,
        skip=spec.skip,
        vol_window=spec.vol_window,
        target_vol=spec.target_vol,
        rebalance_every=spec.rebalance_every,
        max_leverage=spec.max_leverage,
        allow_short=spec.allow_short,
        train_size=spec.train_size,
        test_size=spec.test_size,
        embargo=spec.embargo,
        anchored=spec.anchored,
        n_bars=len(bars),
        first_ts=bars[0].ts.isoformat(),
        last_ts=bars[-1].ts.isoformat(),
        quantstats_version=version("quantstats-lumi"),
        strategy_name=spec.strategy_name,
        strategy_params=spec.strategy_params,
        account_type=spec.account_type,
        null_model=params.null_model,
        tier1_paths=params.tier1_paths,
        tier2_paths=params.tier2_paths,
        tier3_paths=params.tier3_paths,
        n_resamples=params.n_resamples,
        mean_block=params.mean_block,
        threshold=params.threshold,
        confidence=params.confidence,
        dsr_threshold=params.dsr_threshold,
        cpcv_groups=params.cpcv_groups,
        cpcv_test_groups=params.cpcv_test_groups,
        tier1_divergence_tol=params.tier1_divergence_tol,
    )
