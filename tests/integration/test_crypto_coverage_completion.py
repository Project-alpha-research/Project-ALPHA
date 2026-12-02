from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import cast
from urllib.request import Request

import pytest
from typer.testing import CliRunner

from alpha_cli import (
    _crypto_fetch_coingecko,
    _crypto_fetch_geckoterminal,
    _crypto_fetch_result,
    _crypto_snapshot_files,
    crypto_catalog_cmds,
    crypto_data_cmds,
    crypto_feature_cmds,
    crypto_quality_cmds,
    crypto_snapshot_cmds,
    crypto_storage_cmds,
)
from alpha_cli.main import app
from alpha_core import DataError
from alpha_data.crypto.contracts import (
    CryptoDatasetIdentityV1,
    CryptoFamily,
    CryptoQualityReportV1,
)
from alpha_data.crypto.storage import Capacity, CryptoBulkStore

runner = CliRunner()


def test_crypto_storage_projection_covers_ready_and_exact_blocker_states(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = type(
        "Settings",
        (),
        {
            "bulk_data_dir": tmp_path / "Expansion" / "crypto-data",
            "data_dir": tmp_path / "control",
            "bulk_volume_uuid": "TEST-UUID",
            "bulk_storage_backend": "macos_volume_uuid",
        },
    )()
    monkeypatch.setattr("alpha_cli.crypto_storage_cmds.AlphaSettings", lambda: settings)

    class ReadyStore:
        reserve_fraction = 0.15
        minimum_free_bytes = 100
        cloud_root_identity = None
        bulk_root = tmp_path / "Expansion" / "crypto-data"

        def __init__(self, **_kwargs: object) -> None:
            pass

        def verify_ready(self, *, required_bytes: int) -> Capacity:
            assert required_bytes == 0
            return Capacity(total_bytes=1_000, free_bytes=800)

        def inventory(self) -> tuple[dict[str, object], ...]:
            return ({"artifact_kind": "normalized", "artifact_bytes": 12},)

        def cache_size(self) -> int:
            return 7

    monkeypatch.setattr("alpha_cli.crypto_storage_cmds._bulk_store", lambda: ReadyStore())
    ready = runner.invoke(app, ["crypto-data", "storage", "--json"])
    assert ready.exit_code == 0, ready.output
    assert json.loads(ready.stdout)["state"] == "ready"

    class BlockedStore(ReadyStore):
        def verify_ready(self, *, required_bytes: int) -> Capacity:
            raise DataError("crypto bulk volume UUID does not match")

    monkeypatch.setattr("alpha_cli.crypto_storage_cmds._bulk_store", lambda: BlockedStore())
    blocked = runner.invoke(app, ["crypto-data", "storage", "--json"])
    assert blocked.exit_code == 0, blocked.output
    assert json.loads(blocked.stdout)["blocker"] == "bulk_volume_uuid_mismatch"
    assert {
        crypto_storage_cmds._storage_blocker(message)
        for message in (
            "volume not mounted",
            "bad UUID",
            "reserve breached",
            "not writable",
            "other",
        )
    } == {
        "bulk_volume_not_mounted",
        "bulk_volume_uuid_mismatch",
        "bulk_storage_reserve_blocked",
        "bulk_volume_not_writable",
        "bulk_storage_verification_failed",
    }

    invalid_frequency = runner.invoke(
        app, ["crypto-data", "estimate", "market_bars", "--frequency", "2m"]
    )
    assert invalid_frequency.exit_code != 0
    one_minute = runner.invoke(
        app,
        [
            "crypto-data",
            "estimate",
            "market_bars",
            "--frequency",
            "1m",
            "--instruments",
            "51",
        ],
    )
    assert one_minute.exit_code != 0


def test_geckoterminal_pool_history_and_transactions_build_exact_offline_plans(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ohlcv = json.dumps(
        {
            "data": {"attributes": {"ohlcv_list": [[1_786_665_600, 1, 2, 0.5, 1.5, 10]]}},
            "meta": {
                "base": {"address": "0xBase"},
                "quote": {"address": "0xQuote"},
            },
        }
    ).encode()
    trades = json.dumps(
        {
            "data": [
                {
                    "id": "eth_trade_1",
                    "type": "trade",
                    "attributes": {
                        "block_number": 1,
                        "tx_hash": "0xabc",
                        "from_token_amount": "1",
                        "to_token_amount": "2",
                        "price_from_in_usd": "2",
                        "price_to_in_usd": "1",
                        "block_timestamp": "2026-08-14T00:00:00Z",
                        "kind": "buy",
                        "volume_in_usd": "2",
                        "from_token_address": "0xBase",
                        "to_token_address": "0xQuote",
                    },
                }
            ]
        }
    ).encode()
    monkeypatch.setattr(
        _crypto_fetch_geckoterminal,
        "fetch_geckoterminal_public",
        lambda url: trades if url.endswith("/trades") else ohlcv,
    )
    fetched_at = datetime.fromisoformat("2026-08-15T00:00:00+00:00")
    for family, frequency, expected_endpoint in (
        ("dex_ohlcv", "1h", "ohlcv"),
        ("dex_transactions", "transaction_events", "trades"),
    ):
        fetched = crypto_data_cmds._fetch_non_bybit(
            "geckoterminal",
            cast(CryptoFamily, family),
            "0xPool",
            tmp_path,
            base="TOKEN",
            quote="USD",
            category="spot",
            frequency=frequency,
            period=None,
            network="eth",
            pool_address="0xPool",
            metrics=None,
            start=None,
            end=None,
            fetched_at=fetched_at,
        )
        assert isinstance(fetched, _crypto_fetch_result._FetchedAcquisition)
        assert fetched.plan.endpoint == expected_endpoint
        assert fetched.plan.parser(fetched.payload).height == 1

    with pytest.raises(DataError, match="pool-address"):
        crypto_data_cmds._fetch_non_bybit(
            "geckoterminal",
            "dex_ohlcv",
            "0xPool",
            tmp_path,
            base="TOKEN",
            quote="USD",
            category="spot",
            frequency="1h",
            period=None,
            network="eth",
            pool_address=None,
            metrics=None,
            start=None,
            end=None,
            fetched_at=fetched_at,
        )
    with pytest.raises(DataError, match="frequency"):
        crypto_data_cmds._fetch_non_bybit(
            "geckoterminal",
            "dex_ohlcv",
            "0xPool",
            tmp_path,
            base="TOKEN",
            quote="USD",
            category="spot",
            frequency="5m",
            period=None,
            network="eth",
            pool_address="0xPool",
            metrics=None,
            start=None,
            end=None,
            fetched_at=fetched_at,
        )
    with pytest.raises(DataError, match="not authoritative"):
        crypto_data_cmds._fetch_non_bybit(
            "geckoterminal",
            "market_bars",
            "0xPool",
            tmp_path,
            base="TOKEN",
            quote="USD",
            category="spot",
            frequency="1h",
            period=None,
            network="eth",
            pool_address="0xPool",
            metrics=None,
            start=None,
            end=None,
            fetched_at=fetched_at,
        )


def test_coingecko_requested_asset_detail_is_not_mislabeled_as_the_full_catalog(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ALPHA_COINGECKO_API_KEY", "fixture-key")
    requested_urls: list[str] = []

    def fetch(request: Request) -> bytes:
        requested_urls.append(request.full_url)
        return json.dumps(
            {
                "id": "bitcoin",
                "symbol": "btc",
                "name": "Bitcoin",
                "categories": ["Layer 1"],
                "genesis_date": "2009-01-03",
            }
        ).encode()

    monkeypatch.setattr(_crypto_fetch_coingecko, "fetch_coingecko_demo", fetch)
    fetched = crypto_data_cmds._fetch_non_bybit(
        "coingecko",
        "asset_metadata",
        "bitcoin",
        tmp_path,
        base="BTC",
        quote="USD",
        category="spot",
        frequency="catalog_snapshot",
        period=None,
        network=None,
        pool_address=None,
        metrics=None,
        start=None,
        end=None,
        fetched_at=datetime.fromisoformat("2026-08-15T00:00:00+00:00"),
    )

    assert isinstance(fetched, _crypto_fetch_result._FetchedAcquisition)
    assert fetched.plan.endpoint == "coin_detail"
    assert fetched.plan.dataset.instrument == "bitcoin"
    assert fetched.plan.dataset.frequency == "point_in_time_detail"
    assert fetched.plan.dataset.base_asset == "BTC"
    assert fetched.parser_version == "coingecko-detail-v1"
    assert "/coins/bitcoin?" in requested_urls[0]
    assert "market_data=false" in requested_urls[0]


def test_asset_master_rejects_requested_detail_as_a_catalog_source(tmp_path: Path) -> None:
    dataset = CryptoDatasetIdentityV1(
        provider="coingecko",
        venue="coingecko",
        market_type="reference",
        family="asset_metadata",
        instrument="bitcoin",
        base_asset="BTC",
        quote_asset=None,
        frequency="point_in_time_detail",
        units="reference_only",
        timestamp_convention="provider_observation_utc",
    )
    quality = CryptoQualityReportV1(
        dataset_sha256=dataset.content_sha256,
        state="qualified",
        failures=(),
        warnings=(),
        observed_start=datetime.fromisoformat("2026-08-15T00:00:00+00:00"),
        observed_end=datetime.fromisoformat("2026-08-15T00:00:00+00:00"),
        row_count=1,
        correction_lineage=(),
        method_version="crypto-quality-v1",
    )

    class DetailStore:
        bulk_root = tmp_path
        active_checks: list[str] = []

        def require_active(self, manifest_id: str) -> None:
            self.active_checks.append(manifest_id)

        def read_verified_normalized(
            self, _manifest_id: str, *, max_bytes: int
        ) -> tuple[dict[str, object], bytes]:
            manifest: dict[str, object] = {
                "artifact_kind": "normalized",
                "dataset": dataset.to_dict(),
                "quality": quality.to_dict(),
                "artifact_key": "not-read.parquet",
            }
            return manifest, b"not parquet: rejected before the payload is parsed"

    with pytest.raises(DataError, match="authoritative asset_metadata"):
        _crypto_snapshot_files._qualified_normalized_frame(
            cast(CryptoBulkStore, DetailStore()),
            "b" * 64,
            family="asset_metadata",
            instrument="all",
        )
    assert DetailStore.active_checks == ["b" * 64]


def test_crypto_cli_surfaces_storage_and_artifact_failures_without_tracebacks(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def blocked(*_args: object, **_kwargs: object) -> object:
        raise DataError("fixture storage is unavailable")

    monkeypatch.setattr(crypto_catalog_cmds, "_bulk_store", blocked)
    monkeypatch.setattr(crypto_data_cmds, "_bulk_store", blocked)
    monkeypatch.setattr(crypto_feature_cmds, "_bulk_store", blocked)
    monkeypatch.setattr(crypto_quality_cmds, "_bulk_store", blocked)
    monkeypatch.setattr(crypto_snapshot_cmds, "_bulk_store", blocked)
    monkeypatch.setattr(crypto_storage_cmds, "_bulk_store", blocked)
    commands = (
        ["crypto-data", "capabilities", "--json"],
        ["crypto-data", "storage-inventory", "--json"],
        ["crypto-data", "storage-verify", "--json"],
        ["crypto-data", "cache-clean", "--confirm", "--json"],
        ["crypto-data", "coverage", "--json"],
        ["crypto-data", "quality", "a" * 64, "--json"],
        ["crypto-data", "features", "--json"],
        ["crypto-data", "feature-show", "a" * 64, "--json"],
        [
            "crypto-data",
            "snapshot-create",
            "--manifest-id",
            "a" * 64,
            "--json",
        ],
        [
            "crypto-data",
            "acquire",
            "bybit",
            "funding",
            "BTCUSDT",
            "--base",
            "BTC",
            "--quote",
            "USDT",
            "--json",
        ],
    )
    for command in commands:
        result = runner.invoke(app, command)
        assert result.exit_code != 0
        assert "fixture storage is unavailable" in result.output
        assert "Traceback" not in result.output


def test_crypto_cli_translates_immutable_control_artifact_failures(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def blocked(*_args: object, **_kwargs: object) -> object:
        raise DataError("fixture control artifact is invalid")

    monkeypatch.setattr(_crypto_snapshot_files, "_read_asset_master", blocked)
    monkeypatch.setattr(_crypto_snapshot_files, "_read_snapshot", blocked)

    class UnusedStore:
        # Asset-master commands now open the bulk store to verify sources; the control
        # artifact read fails first, so the store must never be touched.
        def __getattr__(self, name: str) -> object:
            raise AssertionError(f"bulk store used before control artifact read: {name}")

    monkeypatch.setattr(crypto_data_cmds, "_bulk_store", UnusedStore)
    monkeypatch.setattr(crypto_snapshot_cmds, "_bulk_store", UnusedStore)
    monkeypatch.setattr(_crypto_snapshot_files, "_bulk_store", UnusedStore)
    commands = (
        ["crypto-data", "asset-master-verify", "a" * 64, "--json"],
        ["crypto-data", "snapshot-verify", "a" * 64, "--json"],
    )
    for command in commands:
        result = runner.invoke(app, command)
        assert result.exit_code != 0
        assert "fixture control artifact is invalid" in result.output
        assert "Traceback" not in result.output


def test_non_bybit_acquisition_contract_rejects_ambiguous_or_unbounded_requests(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("ALPHA_COINGECKO_API_KEY", raising=False)
    now = datetime.fromisoformat("2026-08-15T00:00:00+00:00")
    base = {
        "provider": "binance",
        "family": "market_bars",
        "instrument": "BTCUSDT",
        "base": "BTC",
        "quote": "USDT",
        "category": "spot",
        "frequency": "1d",
        "period": "2026-07",
        "network": None,
        "pool_address": None,
        "metrics": None,
        "start": None,
        "end": None,
    }
    cases: tuple[tuple[dict[str, object], str], ...] = (
        ({"base": "../BTC"}, "identity"),
        ({"provider": "ccxt:coinbase", "family": "funding"}, "diagnostic authority"),
        (
            {"provider": "ccxt:coinbase", "family": "comparison_bars", "category": "linear"},
            "comparison supports",
        ),
        (
            {
                "provider": "ccxt:coinbase",
                "family": "comparison_bars",
                "instrument": "BTC/USDT",
                "period": None,
            },
            "requires --start",
        ),
        (
            {
                "provider": "ccxt:coinbase",
                "family": "comparison_bars",
                "instrument": "ETH/USDT",
                "period": None,
                "start": "2026-08-01",
                "end": "2026-08-02",
            },
            "BASE/QUOTE",
        ),
        ({"category": "option"}, "Binance category"),
        ({"family": "market_membership", "start": "2026-01-01"}, "does not accept"),
        ({"family": "book_snapshots", "period": "2026-07"}, "do not accept"),
        ({"family": "funding"}, "accepts market_bars"),
        (
            {
                "family": "trades",
                "start": "2026-01-01T00:00:00Z",
                "end": "2026-01-02T00:00:00Z",
            },
            "trade archives",
        ),
        ({"period": "2026-13"}, "YYYY-MM"),
        ({"period": None}, "require --period"),
        (
            {
                "frequency": "2m",
                "period": None,
                "start": "2026-01-01T00:00:00Z",
                "end": "2026-01-02T00:00:00Z",
            },
            "kline frequency",
        ),
        ({"provider": "coingecko", "family": "market_reference"}, "scoped process injection"),
        ({"provider": "geckoterminal", "family": "dex_pools", "period": None}, "--network"),
        (
            {
                "provider": "geckoterminal",
                "family": "dex_ohlcv",
                "period": None,
                "network": "eth",
            },
            "--pool-address",
        ),
        (
            {
                "provider": "geckoterminal",
                "family": "dex_ohlcv",
                "period": None,
                "network": "eth",
                "pool_address": "0xabc",
                "frequency": "2h",
            },
            "OHLCV frequency",
        ),
        (
            {
                "provider": "geckoterminal",
                "family": "funding",
                "period": None,
                "network": "eth",
            },
            "not authoritative",
        ),
        ({"provider": "coinmetrics", "family": "funding", "period": None}, "not authoritative"),
        (
            {"provider": "coinmetrics", "family": "onchain_metrics", "period": None},
            "reviewed --metrics",
        ),
        (
            {
                "provider": "coinmetrics",
                "family": "onchain_metrics",
                "period": None,
                "metrics": "AdrActCnt",
            },
            "requires --start",
        ),
        ({"provider": "unknown", "period": None}, "unsupported crypto acquisition provider"),
    )
    for change, message in cases:
        values = base | change
        with pytest.raises(DataError, match=message):
            crypto_data_cmds._fetch_non_bybit(
                cast(str, values["provider"]),
                cast(CryptoFamily, values["family"]),
                cast(str, values["instrument"]),
                tmp_path,
                base=cast(str, values["base"]),
                quote=cast(str, values["quote"]),
                category=cast(str, values["category"]),
                frequency=cast(str, values["frequency"]),
                period=cast(str | None, values["period"]),
                network=cast(str | None, values["network"]),
                pool_address=cast(str | None, values["pool_address"]),
                metrics=cast(str | None, values["metrics"]),
                start=cast(str | None, values["start"]),
                end=cast(str | None, values["end"]),
                fetched_at=now,
            )


def test_read_only_projections_answer_honestly_when_no_volume_is_configured(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """An unconfigured volume has nothing to describe; it is not a broken request.

    ``storage`` already answered this way. Before this, the other four read-only
    projections raised instead, which surfaced as an HTTP 422 on parameter-free
    GETs — the Workstation reporting a bad request when the drive was simply
    never configured.
    """
    monkeypatch.delenv("ALPHA_BULK_VOLUME_UUID", raising=False)
    # AlphaSettings also reads .env from the cwd; on an owner machine that file
    # legitimately configures the volume, which would break this test's premise.
    monkeypatch.chdir(tmp_path)
    expected_next_action = "Configure the reviewed Expansion volume UUID."
    cases = (
        ("capabilities", "canonical_next_action", {"items": [], "count": 0}),
        ("coverage", "canonical_next_action", {"items": [], "count": 0}),
        ("features", "next_action", {"items": [], "count": 0}),
        (
            "storage-inventory",
            "next_action",
            {"manifest_count": 0, "snapshot_count": 0, "cache_bytes": 0, "staging_count": 0},
        ),
    )
    for command, action_key, expected in cases:
        result = runner.invoke(app, ["crypto-data", command, "--json"])
        assert result.exit_code == 0, (command, result.output)
        payload = json.loads(result.output)
        assert payload[action_key] == expected_next_action, command
        for key, value in expected.items():
            assert payload[key] == value, (command, key)


def test_crypto_capabilities_uses_discovery_metadata_not_full_artifact_inventory(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Opening a capability view must not hash every archive artifact on the volume."""
    from alpha_cli import crypto_catalog_cmds
    from alpha_data.crypto.storage import Capacity

    class DiscoveryStore:
        def verify_ready(self, *, required_bytes: int) -> Capacity:
            assert required_bytes == 0
            return Capacity(total_bytes=100, free_bytes=90)

        def metadata_inventory(self) -> tuple[dict[str, object], ...]:
            return ()

        def inventory(self) -> tuple[dict[str, object], ...]:
            raise AssertionError("capability discovery must not verify every artifact")

    monkeypatch.setattr(crypto_catalog_cmds, "_bulk_store", lambda: DiscoveryStore())

    result = runner.invoke(app, ["crypto-data", "capabilities", "--json"])

    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    assert payload["count"] > 0
    assert payload["provider_probe_performed"] is False


def test_storage_inventory_remains_the_explicit_full_verification_command(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Optimizing discovery must not weaken the owner's full artifact audit command."""
    calls: list[str] = []

    class AuditStore:
        staging_root = Path("/missing/staging")

        def verify_ready(self, *, required_bytes: int) -> Capacity:
            assert required_bytes == 0
            return Capacity(total_bytes=100, free_bytes=90)

        def inventory(self, *, include_retired: bool = False) -> tuple[dict[str, object], ...]:
            assert include_retired
            calls.append("full")
            return ()

        def cache_size(self) -> int:
            return 0

    monkeypatch.setattr(crypto_storage_cmds, "_bulk_store", lambda: AuditStore())
    monkeypatch.setattr(crypto_storage_cmds, "_snapshot_root", lambda: Path("/missing/snapshots"))

    result = runner.invoke(app, ["crypto-data", "storage-inventory", "--json"])

    assert result.exit_code == 0, result.output
    assert calls == ["full"]


def test_read_only_projections_still_fail_loud_when_storage_is_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Unconfigured is empty; unavailable is wrong. Only the first answers quietly."""

    def blocked(*_args: object, **_kwargs: object) -> object:
        raise DataError("fixture storage is unavailable")

    monkeypatch.setattr(crypto_catalog_cmds, "_bulk_store", blocked)
    monkeypatch.setattr(crypto_data_cmds, "_bulk_store", blocked)
    monkeypatch.setattr(crypto_feature_cmds, "_bulk_store", blocked)
    monkeypatch.setattr(crypto_quality_cmds, "_bulk_store", blocked)
    monkeypatch.setattr(crypto_storage_cmds, "_bulk_store", blocked)
    for command in ("capabilities", "coverage", "features", "storage-inventory"):
        result = runner.invoke(app, ["crypto-data", command, "--json"])
        assert result.exit_code != 0, command
        assert "fixture storage is unavailable" in result.output, command
        assert "Traceback" not in result.output, command
