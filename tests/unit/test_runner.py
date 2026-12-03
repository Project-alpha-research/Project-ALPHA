"""Walk-forward OOS stitching + deterministic run id (``alpha_cli._runner``).

The OOS curve for a fixed-parameter strategy is one full backtest sliced into the scored test
windows (train windows are warmup only). These tests pin: the stitch equals the concatenation of
the test-window return slices, the warmup floor fails loud, fold bookkeeping is correct, and the
run id is a deterministic function of its inputs.
"""

from __future__ import annotations

import inspect
from datetime import UTC, datetime, timedelta

import numpy as np
import pytest

from alpha_backtest.results import BacktestResult, OrderTrace
from alpha_cli._run_oos_scope import _scope_execution
from alpha_cli._runner import (
    RunSpec,
    run_identity_for,
    source_fingerprint,
    walk_forward_oos,
)
from alpha_cli.validate_cmds import validate
from alpha_core import DataError, ExecutionRejectionTrace
from alpha_data.timeframe import parse_timeframe
from alpha_validation import walk_forward_splits


def _equity_curve(n_returns: int, seed: int) -> tuple[list[tuple[datetime, float]], np.ndarray]:
    """A daily equity curve of ``n_returns + 1`` points; also return the true per-period returns."""
    rets = np.random.default_rng(seed).normal(0.001, 0.01, n_returns)
    vals = 100.0 * np.concatenate(([1.0], np.cumprod(1.0 + rets)))
    start = datetime(2020, 1, 1, tzinfo=UTC)
    curve = [(start + timedelta(days=i), float(v)) for i, v in enumerate(vals)]
    return curve, rets


_WF = dict(train_size=10, test_size=5, embargo=2, anchored=False, periods_per_year=252, min_train=8)


def test_stitch_equals_concatenated_test_windows() -> None:
    curve, rets = _equity_curve(30, seed=0)
    res = walk_forward_oos(curve, **_WF)  # type: ignore[arg-type]
    splits = walk_forward_splits(30, train_size=10, test_size=5, embargo=2)
    expected = np.concatenate([rets[s.test.start : s.test.stop] for s in splits])
    assert np.allclose(res.oos_returns, expected)
    # equity is the stitched curve rebased to 1.0 with a leading point
    assert res.oos_equity[0] == 1.0
    assert np.allclose(res.oos_equity, np.concatenate(([1.0], np.cumprod(1.0 + expected))))
    assert len(res.oos_timestamps) == res.oos_equity.size  # one timestamp per equity point


def test_folds_track_split_bounds_and_are_contiguous() -> None:
    curve, _ = _equity_curve(30, seed=1)
    res = walk_forward_oos(curve, **_WF)  # type: ignore[arg-type]
    splits = walk_forward_splits(30, train_size=10, test_size=5, embargo=2)
    assert len(res.folds) == len(splits)
    for fold, s in zip(res.folds, splits, strict=True):
        assert (fold.test_start, fold.test_end) == (s.test.start, s.test.stop)
        assert (fold.train_start, fold.train_end) == (s.train.start, s.train.stop)
        assert fold.n_test == 5
    # OOS test windows tile with no gaps across folds
    for i in range(len(res.folds) - 1):
        assert res.folds[i + 1].test_start == res.folds[i].test_end


def test_warmup_floor_fails_loud() -> None:
    curve, _ = _equity_curve(30, seed=2)
    with pytest.raises(DataError):
        walk_forward_oos(
            curve,
            train_size=10,
            test_size=5,
            embargo=2,
            anchored=False,
            periods_per_year=252,
            min_train=20,  # train_size 10 < 20 -> first OOS bar would be un-warmed
        )


def test_validate_defaults_clear_the_warmup_floor() -> None:
    # regression: the documented `alpha validate <symbol>` happy path must not fail loud on its own
    # defaults — the default train_size has to clear the warmup floor of the default strategy params
    d = {k: p.default for k, p in inspect.signature(validate).parameters.items()}
    spec = RunSpec(
        lookback=d["lookback"],
        skip=d["skip"],
        vol_window=d["vol_window"],
        target_vol=d["target_vol"],
        rebalance_every=d["rebalance_every"],
        max_leverage=d["max_leverage"],
        allow_short=d["allow_short"],
        periods_per_year=252,
        fee_bps=d["fee_bps"],
        slippage_bps=d["slippage_bps"],
        starting_cash=d["starting_cash"],
        account_type=d["account_type"],
        train_size=d["train_size"],
        test_size=d["test_size"],
        embargo=d["embargo"],
        anchored=d["anchored"],
    )
    assert spec.train_size >= spec.min_train


def test_run_id_is_deterministic_and_sensitive() -> None:
    base = {"symbol": "SPY", "seed": 7, "train_size": 300, "fee_bps": 1.0}
    rid = run_identity_for(base).run_id
    assert len(rid) == 16 and all(c in "0123456789abcdef" for c in rid)
    assert run_identity_for(dict(base)).run_id == rid  # order-independent, value-determined
    assert run_identity_for({**base, "seed": 8}).run_id != rid  # any input change moves the id


def test_run_identity_pins_execution_and_selected_strategy_source() -> None:
    source = "c" * 64
    snapshot = "d" * 64
    identity = run_identity_for(
        {"command": "backtest_run", "symbol": "SPY", "strategy_name": "mean_reversion"},
        source_fingerprint=source,
        snapshot_hash=snapshot,
    )
    fields = identity.manifest_fields()
    assert (
        identity.run_id
        == run_identity_for(
            {"command": "backtest_run", "symbol": "SPY", "strategy_name": "mean_reversion"},
            source_fingerprint=source,
            snapshot_hash=snapshot,
        ).run_id
    )
    assert fields["run_identity_version"] == 3
    assert len(fields["execution_fingerprint"]) == 64
    assert fields["strategy_fingerprint"] is not None
    assert len(fields["strategy_fingerprint"]) == 64
    assert fields["source_fingerprint"] == source
    assert fields["snapshot_hash"] == snapshot
    assert (
        run_identity_for(
            {"command": "backtest_run", "symbol": "SPY", "strategy_name": "breakout"},
            source_fingerprint=source,
            snapshot_hash=snapshot,
        ).strategy_fingerprint
        != identity.strategy_fingerprint
    )
    assert (
        run_identity_for(
            {"command": "backtest_run", "symbol": "SPY", "strategy_name": "mean_reversion"},
            source_fingerprint=source,
            snapshot_hash="e" * 64,
        ).run_id
        != identity.run_id
    )


def test_run_identity_changes_with_observed_source_content() -> None:
    from alpha_core import Bar

    ts = datetime(2024, 1, 2, tzinfo=UTC)
    first = Bar(symbol="SPY", ts=ts, open=100, high=102, low=99, close=101, volume=10)
    revised = first.model_copy(update={"close": 100.5})
    source = source_fingerprint([first])
    revised_source = source_fingerprint([revised])
    assert source != revised_source
    payload = {"command": "backtest_run", "symbol": "SPY"}
    assert (
        run_identity_for(payload, source_fingerprint=source).run_id
        != run_identity_for(payload, source_fingerprint=revised_source).run_id
    )


def test_web_run_context_is_part_of_run_identity(monkeypatch: pytest.MonkeyPatch) -> None:
    payload = {"command": "validate", "symbol": "SPY"}
    without_context = run_identity_for(payload).run_id
    monkeypatch.setenv(
        "ALPHA_RUN_CONTEXT_JSON",
        '{"kind":"standalone_sandbox","schema_version":1,"watermark":"STANDALONE_UNQUALIFIED"}',
    )

    assert run_identity_for(payload).run_id != without_context


def test_run_id_rejects_non_finite_payloads() -> None:
    with pytest.raises(ValueError, match="JSON compliant"):
        _ = run_identity_for({"value": float("nan")}).run_id


def test_resolve_allow_short_defaults_follow_account_type() -> None:
    from alpha_cli._runner import resolve_allow_short

    assert resolve_allow_short(None, "MARGIN") is True
    assert resolve_allow_short(None, "CASH") is False
    assert resolve_allow_short(None, "cash") is False
    assert resolve_allow_short(False, "MARGIN") is False
    assert resolve_allow_short(True, "MARGIN") is True
    assert resolve_allow_short(True, "CASH") is True  # passed through; engine fails loud


def test_cash_account_with_shorts_fails_loud() -> None:
    # Empirically verified: a CASH venue denies a short-entry SELL wholesale, so the strategy
    # cannot even flatten and silently rides a stale long through drawdowns.
    import pytest

    from alpha_cli._runner import RunSpec, run_full_backtest
    from alpha_core import DataError
    from tests.fixtures.nautilus_fixtures import trend_bars

    spec = RunSpec(
        lookback=5,
        skip=1,
        vol_window=5,
        target_vol=0.15,
        rebalance_every=5,
        max_leverage=1.0,
        allow_short=True,
        periods_per_year=252,
        fee_bps=0.0,
        slippage_bps=0.0,
        starting_cash=1_000_000.0,
        account_type="CASH",
        train_size=10,
        test_size=5,
        embargo=0,
        anchored=False,
    )
    with pytest.raises(DataError, match="allow_short.*CASH|CASH.*allow_short"):
        run_full_backtest(trend_bars("AAPL", 1.0), spec)


def test_load_bars_with_snapshot_reads_the_frozen_data(tmp_path) -> None:  # type: ignore[no-untyped-def]
    # --snapshot was previously provenance-only: the manifest recorded the id while the run read
    # the live (mutable, wholesale-replaced) store. The snapshot must be what the run consumes.
    from datetime import UTC as _UTC
    from datetime import datetime as _dt

    import polars as pl
    import pytest

    from alpha_cli._runner import load_bars
    from alpha_core import DataError
    from alpha_data.snapshot import create_snapshot
    from alpha_data.store import ParquetStore

    def frame(closes: list[float]) -> pl.DataFrame:
        return pl.DataFrame(
            {
                "ts": [_dt(2024, 1, 2 + i, tzinfo=_UTC) for i in range(len(closes))],
                "open": closes,
                "high": [c + 1 for c in closes],
                "low": [c - 1 for c in closes],
                "close": closes,
                "volume": [1.0] * len(closes),
            }
        )

    data_dir = tmp_path
    store = ParquetStore(data_dir / "store")
    store.write_bars("AAPL", frame([100.0, 101.0, 102.0]))
    create_snapshot(
        store,
        data_dir / "snapshots",
        "snap1",
        ["AAPL"],
        source="yfinance",
        adapter_version="1",
        parser_version="2",
        created_at=_dt(2026, 1, 1, tzinfo=_UTC),
    )
    # the live store moves on; the snapshot must not
    store.write_bars("AAPL", frame([500.0, 501.0, 502.0]))

    live, _ = load_bars("AAPL", data_dir=data_dir)
    frozen, sid = load_bars("AAPL", data_dir=data_dir, snapshot_id="snap1")
    assert [b.close for b in live] == [500.0, 501.0, 502.0]
    assert [b.close for b in frozen] == [100.0, 101.0, 102.0]  # the frozen data, not the store
    assert sid == "snap1"
    with pytest.raises(DataError):
        load_bars("AAPL", data_dir=data_dir, snapshot_id="no-such-snapshot")
    with pytest.raises(DataError, match="invalid snapshot id"):
        load_bars("AAPL", data_dir=data_dir, snapshot_id="../../outside")


def test_scoped_execution_keeps_only_in_window_pretrade_rejections() -> None:
    jan2 = datetime(2020, 1, 2, tzinfo=UTC)
    jan3 = datetime(2020, 1, 3, tzinfo=UTC)
    result = BacktestResult(
        orders=2,
        fills=0,
        trades=[],
        equity_curve=[(jan2, 100.0)],
        rejected=3,
        order_trace=(
            OrderTrace(1, jan2, "AAPL.SIM", "BUY", 10.0, 0.0, "DENIED"),
            OrderTrace(2, jan3, "AAPL.SIM", "BUY", 10.0, 0.0, "DENIED"),
        ),
        execution_rejections=(
            ExecutionRejectionTrace(
                ts=jan2,
                instrument_id="AAPL.SIM",
                side="BUY",
                requested_quantity=1.0,
                reference_price=101.0,
                available_cash=100.0,
                estimated_fee=0.01,
                required_cash=101.01,
                reason="cash_notional_exceeds_free_balance",
            ),
            ExecutionRejectionTrace(
                ts=jan3,
                instrument_id="AAPL.SIM",
                side="BUY",
                requested_quantity=1.0,
                reference_price=101.0,
                available_cash=100.0,
                estimated_fee=0.01,
                required_cash=101.01,
                reason="cash_notional_exceeds_free_balance",
            ),
        ),
    )
    scoped = _scope_execution(
        result,
        equity=[(jan2, 100.0)],
        execution_dates={jan2.date()},
        decision_dates={datetime(2020, 1, 1, tzinfo=UTC).date()},
    )
    assert scoped.orders == 1
    assert scoped.rejected == 2  # one venue denial plus one pre-submit affordability rejection
    assert len(scoped.execution_rejections) == 1
    assert scoped.execution_rejections[0].ts == jan2


def test_all_bars_in_the_held_back_period_say_so_in_plain_words(
    monkeypatch: pytest.MonkeyPatch, tmp_path: object
) -> None:
    import polars as pl

    from alpha_cli import _runner
    from alpha_core.reserve import RESERVED_INSTANT

    stamps = [RESERVED_INSTANT + timedelta(days=i) for i in range(3)]

    class _Reader:
        def __init__(self, *args: object, **kwargs: object) -> None:
            pass

        def as_of(self, symbol: str, when: datetime) -> pl.DataFrame:
            return pl.DataFrame({"ts": stamps})

    monkeypatch.setattr("alpha_data.pit.PointInTimeReader", _Reader)
    stored = parse_timeframe("5m")
    when = RESERVED_INSTANT - timedelta(microseconds=1)
    text = _runner._few_bars_message("SPY", when, 0, object(), {}, stored, None)
    assert text.startswith("need >= 2 bars for 'SPY' as of 2023-12-31, got 0")
    assert "held-back period" in text and "pull earlier history" in text
    later = _runner._few_bars_message(
        "SPY", RESERVED_INSTANT + timedelta(days=9), 0, object(), {}, stored, None
    )
    assert "held-back" not in later
    stamps[:] = [RESERVED_INSTANT - timedelta(days=5), *stamps]
    earlier = _runner._few_bars_message("SPY", when, 0, object(), {}, stored, None)
    assert "held-back" not in earlier
