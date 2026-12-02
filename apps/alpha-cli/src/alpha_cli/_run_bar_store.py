"""Where a run's bars are stored: the live or frozen store, its calendar and its snapshot hash."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import TYPE_CHECKING

from alpha_core import DataError
from alpha_data.snapshot import snapshot_manifest_hash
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


def verified_snapshot_hash(
    data_dir: Path, snapshot_id: str | None, *, timeframe: str = "1D"
) -> str | None:
    """Resolve one frozen snapshot to the exact verified manifest digest used by run identity."""
    if snapshot_id is None:
        return None
    crypto_path = data_dir / "crypto" / "snapshots" / f"{snapshot_id}.json"
    if crypto_path.exists():
        if crypto_path.is_symlink() or not crypto_path.is_file():
            raise DataError("crypto snapshot manifest path is unsafe")
        from alpha_data.crypto.contracts import CryptoSnapshotV1

        try:
            raw = crypto_path.read_bytes()
            parsed: object = json.loads(raw)
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise DataError("crypto snapshot manifest is unavailable or corrupt") from exc
        snapshot = CryptoSnapshotV1.from_dict(parsed)
        if snapshot.snapshot_id != snapshot_id:
            raise DataError("crypto snapshot manifest identity does not match its filename")
        return hashlib.sha256(raw).hexdigest()
    from alpha_data.snapshot import resolve_snapshot_dir

    return snapshot_manifest_hash(
        resolve_snapshot_dir(data_dir / "snapshots", snapshot_id), timeframe=timeframe
    )
