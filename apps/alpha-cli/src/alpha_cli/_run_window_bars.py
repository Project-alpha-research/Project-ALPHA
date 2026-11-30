"""The bars of a run's chart window: PIT candles through the CLI, windowed and downsampled."""

from __future__ import annotations

import json
import math
import os
import subprocess
from collections.abc import Mapping
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from alpha_cli import run_price
from alpha_core import DataError

_ALPHA_BIN = "alpha"
_PROJECTION_TIMEOUT_S = 30.0
_PROCESS_ENV_NAMES = frozenset(
    {"LANG", "LC_ALL", "LC_CTYPE", "PATH", "PYTHONPATH", "TMPDIR", "TZ", "VIRTUAL_ENV"}
)
_DATA_ENV_NAMES = frozenset({"ALPHA_BULK_DATA_DIR", "ALPHA_BULK_VOLUME_UUID"})


def _indices(size: int, limit: int) -> list[int]:
    if size <= limit:
        return list(range(size))
    if limit == 1:
        return [0]
    return [round(index * (size - 1) / (limit - 1)) for index in range(limit)]


def _in_window(value: datetime, lower: date | None, cutoff: date | None) -> bool:
    day = value.astimezone(UTC).date()
    return (lower is None or day >= lower) and (cutoff is None or day <= cutoff)


def _candle_rows(
    symbol: str,
    snapshot: str,
    *,
    data_dir: Path,
    start: str | None,
    end: str | None,
    expected_snapshot_hash: str | None = None,
    bars: Mapping[str, Any] | None = None,
) -> list[dict[str, float]]:
    """Load PIT candles through the canonical CLI without importing the data/engine stack.

    ``bars`` is the run manifest: an intraday or resampled run records ``timeframe``,
    ``source_timeframe`` and ``session``, and its candles are read the same way (a daily
    manifest has none of them, so its call is unchanged).
    """
    args = ["data", "candles", symbol, "--snapshot", snapshot, "--json"]
    for key, option in (
        ("timeframe", "--timeframe"),
        ("source_timeframe", "--from-timeframe"),
        ("session", "--session"),
    ):
        value = bars.get(key) if bars is not None else None
        if isinstance(value, str) and value:
            args.append(f"{option}={value}")  # one argv item: a value is never an option
    if expected_snapshot_hash is not None:
        args.extend(["--expected-snapshot-hash", expected_snapshot_hash])
    if start is not None:
        args.extend(["--start", start])
    if end is not None:
        args.extend(["--end", end])
    allowed = _PROCESS_ENV_NAMES | _DATA_ENV_NAMES
    env = {name: value for name, value in os.environ.items() if name in allowed}  # noqa: TID251
    env["ALPHA_DATA_DIR"] = str(data_dir)
    try:
        proc = subprocess.run(
            [_ALPHA_BIN, *args],
            capture_output=True,
            text=True,
            env=env,
            check=False,
            timeout=_PROJECTION_TIMEOUT_S,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise DataError(f"could not load snapshot candles for {symbol!r}") from exc
    if proc.returncode != 0:
        detail = proc.stderr.strip() or proc.stdout.strip() or "no CLI output"
        raise DataError(f"could not load snapshot candles for {symbol!r}: {detail}")
    try:
        payload = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise DataError(f"invalid candle projection for {symbol!r}") from exc
    if not isinstance(payload, dict) or not isinstance(payload.get("bars"), list):
        raise DataError(f"invalid candle projection for {symbol!r}")
    rows: list[dict[str, float]] = []
    for raw in payload["bars"]:
        if not isinstance(raw, dict):
            raise DataError(f"invalid candle row for {symbol!r}")
        row: dict[str, float] = {}
        for field in ("t", "o", "h", "l", "c", "v"):
            value = raw.get(field)
            if not isinstance(value, int | float) or isinstance(value, bool):
                raise DataError(f"invalid candle field {field!r} for {symbol!r}")
            number = float(value)
            if not math.isfinite(number):
                raise DataError(f"non-finite candle field {field!r} for {symbol!r}")
            row[field] = number
        rows.append(row)
    return rows


def _bars(
    run_id: str,
    manifest: dict[str, Any],
    *,
    data_dir: Path,
    limit: int,
    start: str | None,
    end: str | None,
    lower: date | None,
    cutoff: date | None,
) -> tuple[str, list[dict[str, float]], bool]:
    symbol = manifest.get("symbol")
    snapshot = manifest.get("snapshot_id")
    if not isinstance(snapshot, str) and isinstance(manifest.get("spine"), dict):
        # A rule test saves no snapshot: its bars show only when they hash to its recorded source.
        status, rows = run_price.verified_bars(run_id, data_dir=data_dir)
        if status != "available":
            return status, [], False
        return _window_rows(rows, limit, lower, cutoff)
    if not isinstance(symbol, str):
        return "not_applicable", [], False
    if not isinstance(snapshot, str):
        return "snapshot_unavailable", [], False
    try:
        kwargs: dict[str, Any] = {}
        if manifest.get("command") == "research_daily_rule_projection_v1":
            expected_hash = manifest.get("snapshot_hash")
            if not isinstance(expected_hash, str):
                raise DataError("daily chart requires its frozen snapshot hash")
            kwargs["expected_snapshot_hash"] = expected_hash
        rows = _candle_rows(
            symbol,
            snapshot,
            data_dir=data_dir,
            start=start,
            end=end,
            bars=manifest,
            **kwargs,
        )
    except DataError:
        return "snapshot_unavailable", [], False
    return _window_rows(rows, limit, lower, cutoff)


def _window_rows(
    rows: list[dict[str, float]], limit: int, lower: date | None, cutoff: date | None
) -> tuple[str, list[dict[str, float]], bool]:
    windowed = [
        row for row in rows if _in_window(datetime.fromtimestamp(row["t"], tz=UTC), lower, cutoff)
    ]
    selected = _indices(len(windowed), limit)
    return "available", [windowed[index] for index in selected], len(windowed) > limit
