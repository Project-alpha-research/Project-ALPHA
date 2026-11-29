"""The RD-Agent panel freeze and funding: moved out of `_rdagent_judge` unchanged."""

from __future__ import annotations

import io
import json
from datetime import date
from pathlib import Path
from typing import Any

import polars as pl

from alpha_cli import _rdagent_identity as identity
from alpha_cli import _rdagent_membership as membership
from alpha_cli import _rdagent_universe as universes
from alpha_cli._rdagent_judge import PANEL_COLUMNS, _days, canonical, exclusive, sha, validate_panel
from alpha_cli.crypto_bulk_store import configured_crypto_bulk_store
from alpha_cli.toolbox.reserve import RESERVED_DAY
from alpha_core import DataError
from alpha_data.context.daily_funding import daily_funding_with_sources


def _alpaca_viability(data_dir: Path, spec: dict[str, Any]) -> None:
    """Read-only count of a stock universe's names in the Alpaca store; refuses too few."""
    import tomllib

    registry = data_dir / "stores.toml"
    try:
        stores = tomllib.loads(registry.read_text()) if registry.exists() else {}
    except (OSError, ValueError) as error:
        raise DataError(f"unreadable stores.toml: {error}") from error
    if not isinstance(stores.get("alpaca"), str):
        raise DataError("no 'alpaca' store is registered in stores.toml")
    bars = (data_dir / stores["alpaca"]).resolve() / "store" / "bars"
    wanted = spec["instruments"]
    present = sorted(
        p.stem for p in bars.glob("*.parquet") if wanted == "all-in-store" or p.stem in wanted
    )
    if len(present) < spec["min_universe"]:
        raise DataError(
            f"universe {spec['name']!r}: the Alpaca store has {len(present)} of its names "
            f"({', '.join(present) or 'none'}); cross-sectional thirds need at least "
            f"{spec['min_universe']}"
        )


FUNDING_EXCLUSIONS = {"COCOSUSDT": "perp identity across the 2023 rename is unresolved"}
FUNDING_COLUMNS = ("funding_sum", "funding_last", "funding_count")


def _panel_funding(
    funding_dir: Path, raw_panel: pl.DataFrame, breaks: list[dict[str, Any]]
) -> tuple[pl.DataFrame, dict[str, str]]:
    names = sorted(
        name
        for name in raw_panel["instrument"].unique()
        if name not in FUNDING_EXCLUSIONS and not name.startswith("1000")
    )
    daily, sources = daily_funding_with_sources(
        funding_dir, names, min(raw_panel["date"]), max(raw_panel["date"])
    )
    daily = daily.rename({"symbol": "instrument"})
    for entry in breaks:
        if entry["reason"] == "ticker_reused":
            daily = daily.filter(
                ~(
                    (pl.col("instrument") == entry["instrument"])
                    & (pl.col("date") >= date.fromisoformat(entry["new_from"]))
                )
            )
    # Join on the exchange ticker first. Relabel carries the attached values along with bars.
    attached = raw_panel.join(daily, on=["date", "instrument"], how="left")
    labelled, _ = identity.relabel(attached, breaks)
    return (
        labelled.filter(pl.col("funding_count").is_not_null())
        .select("date", "instrument", *FUNDING_COLUMNS)
        .sort("date", "instrument"),
        sources,
    )


def _funding_receipt(
    out: Path, funding: pl.DataFrame, panel: pl.DataFrame, sources: dict[str, str]
) -> dict[str, Any]:
    buffer = io.BytesIO()
    funding.write_parquet(buffer)
    payload = buffer.getvalue()
    exclusive(out / "funding.parquet", payload)
    coverage = {
        str(year): funding.filter(pl.col("date").dt.year() == year).height
        / panel.filter(pl.col("date").dt.year() == year).height
        for year in sorted(panel["date"].dt.year().unique())
    }
    return {
        "sha256": sha(payload),
        "source_table_hashes": sources,
        "names": sorted(funding["instrument"].unique()),
        "coverage_by_year": coverage,
    }


def freeze(
    data_dir: Path, out: Path, universe: Path | None = None, funding_dir: Path | None = None
) -> dict[str, Any]:
    spec = universes.load(universe)
    data_dir = Path(spec.get("data_dir", data_dir))
    if "data_dir" in spec and not data_dir.is_dir():
        raise DataError(f"universe data_dir {data_dir} is not an existing directory")
    if spec["source"] == "alpaca-us-equities":
        _alpaca_viability(data_dir, spec)
    universes.evaluable(spec)
    if spec["source"] != "binance-spot":
        raise DataError(f"universe source {spec['source']!r} has no panel reader yet")
    store = configured_crypto_bulk_store(data_dir)
    frames: list[pl.DataFrame] = []
    manifests, hashes = [], set()
    selector = {
        "family": "market_bars",
        "venue": "binance",
        "market_type": "spot",
        "frequency": "1d",
        "timestamp_convention": "interval_start_utc",
    }
    for path in sorted((data_dir / "crypto/manifests").glob("*.json")):
        manifest = json.loads(path.read_bytes())
        if manifest.get("artifact_kind") != "normalized" or any(
            manifest.get("dataset", {}).get(k) != v for k, v in selector.items()
        ):
            continue
        verified, payload = store.read_verified_normalized(path.stem, max_bytes=32 * 1024 * 1024)
        quality: Any = verified["quality"]
        dataset: Any = verified["dataset"]
        # Missing days inside a month are the gaps the panel receipt records (decision 1), so a
        # month whose only warning is its cadence gap is accepted; anything else still fails.
        gap_only = quality["state"] == "warning" and list(quality["warnings"]) == ["cadence_gap"]
        if (quality["state"] != "qualified" and not gap_only) or quality["failures"]:
            raise DataError(f"unqualified normalized artifact: {path.stem}")
        digest = str(verified["artifact_sha256"])
        if (
            spec["instruments"] != "all-in-store"
            and dataset["instrument"] not in spec["instruments"]
        ):
            continue
        manifests.append({"manifest_id": path.stem, "artifact_sha256": digest})
        capture = (str(dataset["instrument"]), digest)
        if capture in hashes:
            continue
        hashes.add(capture)
        raw = pl.read_parquet(io.BytesIO(payload))
        days = _days(raw, "open_time")
        # Validate order within each artifact before merging chronological captures.
        if not days.is_sorted():
            raise DataError("disordered artifact")
        frame = (
            raw.with_columns(
                days.alias("date"), pl.lit(str(dataset["instrument"])).alias("instrument")
            )
            .rename({"base_volume": "volume"})
            .filter(pl.col("date") < RESERVED_DAY)
            .select(PANEL_COLUMNS)
            .with_columns(pl.col(PANEL_COLUMNS[2:]).cast(pl.Float64))
        )
        frames.append(frame)
    if not frames:
        raise DataError("no qualified Binance spot daily bars")
    panel = validate_panel(pl.concat(frames).sort(["date", "instrument"]))
    if universe is not None:
        present = panel["instrument"].n_unique()
        missing = (
            sorted(set(spec["instruments"]) - set(panel["instrument"].to_list()))
            if spec["instruments"] != "all-in-store"
            else []
        )
        if missing or present < spec["min_universe"]:
            raise DataError(
                f"universe {spec['name']!r}: the store has {present} of its instruments"
                + (f" (missing {', '.join(missing)})" if missing else "")
                + f"; cross-sectional thirds need at least {spec['min_universe']}"
            )
    funding = (
        _panel_funding(funding_dir, panel, spec.get("identity_breaks", []))
        if funding_dir is not None
        else None
    )
    panel, breaks = identity.relabel(panel, spec.get("identity_breaks", []))
    panel = validate_panel(panel)
    if universe is not None and panel["instrument"].n_unique() < spec["min_universe"]:
        raise DataError(
            f"universe after identity joins needs at least {spec['min_universe']} instruments"
        )
    identity.check_jumps(panel)
    summary = membership.panel_summary(panel)
    summary.update(universes.disclosure(spec, summary))
    out.mkdir(parents=True, exist_ok=False)
    buffer = io.BytesIO()
    panel.write_parquet(buffer)
    payload = buffer.getvalue()
    exclusive(out / "panel.parquet", payload)
    receipt = {
        "schema": "AlphaRdagentFactorPanelV1",
        "manifests": manifests,
        "identity_breaks": [b for b in breaks if b["reason"] == "ticker_reused"],
        "identity_rescales": [b for b in breaks if b["reason"] == "redenominated"],
        "identity_joins": [b for b in breaks if b["reason"] == "renamed"],
        "identity_jump_policy": identity.JUMP_POLICY,
        **summary,
        "rows": panel.height,
        "panel_sha256": sha(payload),
    }
    if universe is not None:
        receipt["universe_sha256"] = sha(canonical(spec))
        exclusive(out / "universe.json", canonical(spec))
    if funding is not None:
        receipt["funding"] = _funding_receipt(out, funding[0], panel, funding[1])
    exclusive(out / "panel-receipt.json", canonical(receipt))
    return receipt
