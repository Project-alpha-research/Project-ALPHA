"""Where a run's bars are stored: the live or frozen store, and its calendar."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from alpha_core import DataError
from alpha_data.timeframe import BarTimeframe

if TYPE_CHECKING:
    from alpha_data.store import ParquetStore


def _calendar_for(symbol: str, provenance: dict[str, object] | None) -> str | None:
    dataset = provenance.get("dataset") if provenance is not None else None
    if isinstance(dataset, dict):
        if dataset["asset_class"] == "crypto":
            return None
        calendar = dataset["calendar"]
        if not isinstance(calendar, str):
            raise DataError(f"invalid dataset calendar for {symbol!r}")
        return calendar
    return None if "/" in symbol else "XNYS"


def _bar_store(
    symbol: str,
    *,
    data_dir: Path,
    snapshot_id: str | None,
    stored: BarTimeframe,
    session: str | None,
) -> tuple[ParquetStore, str | None, str]:
    from alpha_data.sessions import check_session, default_session
    from alpha_data.snapshot import resolve_snapshot_dir, verify_snapshot
    from alpha_data.store import ParquetStore
    from alpha_data.timeframe import store_dir

    if snapshot_id is not None:
        root = resolve_snapshot_dir(data_dir / "snapshots", snapshot_id)
        # re-hash against the manifest before trusting the bytes; refuses another bar size
        verify_snapshot(root, timeframe=stored.canonical)
    else:
        root = store_dir(data_dir, stored)
    store = ParquetStore(root)
    provenance = store.read_provenance(symbol)
    dataset = provenance.get("dataset") if provenance is not None else None
    if isinstance(dataset, dict) and dataset["timeframe"] != stored.canonical:
        raise DataError(
            f"{symbol!r} dataset timeframe {dataset['timeframe']} differs from requested "
            f"stored timeframe {stored.canonical}"
        )
    calendar = _calendar_for(symbol, provenance)
    scope = session or default_session(calendar)
    check_session(scope, calendar)
    return store, calendar, scope
