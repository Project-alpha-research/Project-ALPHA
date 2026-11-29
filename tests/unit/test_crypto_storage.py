from __future__ import annotations

import hashlib
import json
import plistlib
import subprocess
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

import pytest

from alpha_core import DataError
from alpha_core.config import AlphaSettings
from alpha_data.crypto import storage, storage_staging
from alpha_data.crypto.contracts import (
    CryptoDatasetIdentityV1,
    CryptoQualityReportV1,
)
from alpha_data.crypto.storage import Capacity, CryptoBulkStore
from alpha_data.crypto.storage_staging import StagingHandle, StagingLifecycle

UUID = "758CBD77-1003-3BA3-AD28-1D647F5E2A08"


def test_bulk_storage_settings_are_explicit_and_ci_safe(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ALPHA_BULK_DATA_DIR", "/Volumes/Expansion/Project-ALPHA/crypto-data")
    monkeypatch.setenv("ALPHA_BULK_VOLUME_UUID", UUID)
    settings = AlphaSettings(_env_file=None)

    assert settings.bulk_data_dir == Path("/Volumes/Expansion/Project-ALPHA/crypto-data")
    assert settings.bulk_volume_uuid == UUID

    monkeypatch.delenv("ALPHA_BULK_DATA_DIR")
    monkeypatch.delenv("ALPHA_BULK_VOLUME_UUID")
    isolated = AlphaSettings(_env_file=None)
    assert isolated.bulk_data_dir == Path("data/bulk")
    assert isolated.bulk_volume_uuid is None


def test_macos_volume_uuid_queries_containing_mount_point(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    volume = tmp_path / "Expansion"
    nested = volume / "Project-ALPHA" / "crypto-data"
    nested.mkdir(parents=True)
    monkeypatch.setattr(
        "alpha_data.crypto.storage.os.path.ismount", lambda path: Path(path) == volume
    )
    monkeypatch.setenv("ALPHA_COINGECKO_API_KEY", "must-not-cross-diskutil-boundary")
    observed: list[list[str]] = []
    observed_environment: dict[str, str] = {}

    def fake_run(args: list[str], **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        observed.append(args)
        environment = kwargs.get("env")
        assert isinstance(environment, dict)
        observed_environment.update(environment)
        return subprocess.CompletedProcess(
            args,
            0,
            stdout=plistlib.dumps({"VolumeUUID": UUID}),
            stderr=b"",
        )

    monkeypatch.setattr("alpha_data.crypto.storage.subprocess.run", fake_run)

    assert storage.macos_volume_uuid(nested) == UUID
    assert observed == [["diskutil", "info", "-plist", str(volume)]]
    assert "ALPHA_COINGECKO_API_KEY" not in observed_environment


def _store(tmp_path: Path, *, actual_uuid: str = UUID, free: int = 1_000_000) -> CryptoBulkStore:
    bulk = tmp_path / "bulk"
    bulk.mkdir(parents=True)
    return CryptoBulkStore(
        bulk_root=bulk,
        manifest_root=tmp_path / "internal" / "crypto" / "manifests",
        expected_volume_uuid=UUID,
        volume_uuid=lambda _: actual_uuid,
        capacity=lambda _: Capacity(total_bytes=2_000_000, free_bytes=free),
        reserve_fraction=0.15,
        minimum_free_bytes=100,
    )


def test_missing_or_substituted_bulk_volume_fails_closed(tmp_path: Path) -> None:
    missing = CryptoBulkStore(
        bulk_root=tmp_path / "missing",
        manifest_root=tmp_path / "internal",
        expected_volume_uuid=UUID,
        volume_uuid=lambda _: UUID,
        capacity=lambda _: Capacity(total_bytes=2_000_000, free_bytes=1_000_000),
        minimum_free_bytes=100,
    )
    with pytest.raises(DataError, match="not mounted"):
        missing.verify_ready(required_bytes=1)
    with pytest.raises(DataError, match="UUID"):
        _store(tmp_path / "wrong", actual_uuid="WRONG").verify_ready(required_bytes=1)


def test_capacity_reserve_fails_before_writing(tmp_path: Path) -> None:
    store = _store(tmp_path, free=300_050)
    with pytest.raises(DataError, match="reserve"):
        store.verify_ready(required_bytes=100)
    assert not (tmp_path / "bulk" / "raw").exists()


def test_resumable_publication_writes_external_blob_then_internal_manifest(tmp_path: Path) -> None:
    store = _store(tmp_path)
    staging = store.begin_staging(
        provider="binance", receipt_id="r_abc", logical_name="BTCUSDT-1d.csv.gz", expected_bytes=6
    )
    staging = store.append_staging(staging, b"abc")
    staging = store.append_staging(staging, b"def")
    manifest = store.publish_staging(
        staging, expected_sha256="bef57ec7f53a6d40beb640a780a639c83bc29ac8a9816f1fc6c5c6dcd93c4721"
    )

    assert store.verify_manifest(manifest["manifest_id"]) == manifest
    assert manifest["artifact_key"] == "raw/binance/r_abc/BTCUSDT-1d.csv.gz"
    assert str(tmp_path) not in json.dumps(manifest)
    assert not store.staging_root.joinpath(staging.staging_id).exists()

    blob = store.bulk_root / manifest["artifact_key"]
    blob.write_bytes(b"tampered")
    with pytest.raises(DataError, match="integrity"):
        store.verify_manifest(manifest["manifest_id"])


def test_normalized_publication_is_bound_to_raw_input_dataset_and_quality(tmp_path: Path) -> None:
    store = _store(tmp_path)
    raw_handle = store.begin_staging(
        provider="bybit", receipt_id="r_raw", logical_name="funding.json", expected_bytes=3
    )
    raw_handle = store.append_staging(raw_handle, b"raw")
    raw = store.publish_staging(
        raw_handle,
        expected_sha256=hashlib.sha256(b"raw").hexdigest(),
    )
    payload = b"PAR1-normalized-funding"
    digest = hashlib.sha256(payload).hexdigest()
    dataset = CryptoDatasetIdentityV1(
        provider="bybit",
        venue="bybit",
        market_type="linear",
        family="funding",
        instrument="BTCUSDT",
        base_asset="BTC",
        quote_asset="USDT",
        frequency="funding_interval",
        units="dimensionless_rate",
        timestamp_convention="provider_event_utc",
    )
    quality = CryptoQualityReportV1(
        dataset_sha256=digest,
        method_version="crypto-quality-v1",
        state="qualified",
        failures=(),
        warnings=(),
        observed_start=datetime(2026, 8, 14, tzinfo=UTC),
        observed_end=datetime(2026, 8, 15, tzinfo=UTC),
        row_count=2,
        correction_lineage=(),
    )

    normalized = store.publish_normalized(
        payload,
        dataset=dataset,
        input_manifest_ids=(str(raw["manifest_id"]),),
        quality=quality,
    )

    assert normalized["artifact_kind"] == "normalized"
    assert normalized["dataset"] == dataset.to_dict()
    assert normalized["quality"] == quality.to_dict()
    assert normalized["input_manifest_ids"] == [raw["manifest_id"]]
    assert store.verify_manifest(normalized["manifest_id"]) == normalized
    assert str(tmp_path) not in json.dumps(normalized)

    derived = store.publish_derived(
        b"PAR1-derived-comparison",
        derived_kind="market-comparison",
        input_manifest_ids=(str(normalized["manifest_id"]),),
        metadata={"comparison_id": "a" * 64, "automatic_substitution": False},
    )
    assert derived["artifact_kind"] == "derived"
    assert derived["input_manifest_ids"] == [normalized["manifest_id"]]
    assert store.verify_manifest(derived["manifest_id"]) == derived

    with pytest.raises(DataError, match="raw input manifest"):
        store.publish_normalized(
            payload,
            dataset=dataset,
            input_manifest_ids=("a" * 64,),
            quality=quality,
        )
    with pytest.raises(DataError, match="not normalized"):
        store.publish_derived(
            b"PAR1-bad-derived",
            derived_kind="market-comparison",
            input_manifest_ids=(str(raw["manifest_id"]),),
            metadata={},
        )


def test_read_verified_normalized_rechecks_kind_hash_lineage_and_size(tmp_path: Path) -> None:
    store = _store(tmp_path)
    raw_payload = b"raw"
    raw_handle = store.begin_staging(
        provider="defillama", receipt_id="a" * 64, logical_name="defi_tvl.json", expected_bytes=3
    )
    raw_handle = store.append_staging(raw_handle, raw_payload)
    raw = store.publish_staging(raw_handle, expected_sha256=hashlib.sha256(raw_payload).hexdigest())
    payload = b"PAR1-bounded-normalized-fixture"
    digest = hashlib.sha256(payload).hexdigest()
    dataset = CryptoDatasetIdentityV1(
        provider="defillama",
        venue="defillama",
        market_type="network",
        family="defi_tvl",
        instrument="ethereum",
        base_asset=None,
        quote_asset="USD",
        frequency="1d",
        units="usd",
        timestamp_convention="utc_day_start_available_next_day",
    )
    quality = CryptoQualityReportV1(
        dataset_sha256=digest,
        method_version="crypto-quality-v1",
        state="qualified",
        failures=(),
        warnings=(),
        observed_start=datetime(2026, 1, 1, tzinfo=UTC),
        observed_end=datetime(2026, 1, 1, tzinfo=UTC),
        row_count=1,
        correction_lineage=(),
    )
    normalized = store.publish_normalized(
        payload,
        dataset=dataset,
        input_manifest_ids=(str(raw["manifest_id"]),),
        quality=quality,
    )

    manifest, reopened = store.read_verified_normalized(
        str(normalized["manifest_id"]), max_bytes=len(payload)
    )

    assert manifest == normalized
    assert reopened == payload
    with pytest.raises(DataError, match="size limit"):
        store.read_verified_normalized(str(normalized["manifest_id"]), max_bytes=len(payload) - 1)
    with pytest.raises(DataError, match="size limit"):
        store.read_verified_normalized(str(normalized["manifest_id"]), max_bytes=33 * 1024 * 1024)
    with pytest.raises(DataError, match="normalized"):
        store.read_verified_normalized(str(raw["manifest_id"]), max_bytes=100)

    artifact = store.bulk_root / str(normalized["artifact_key"])
    artifact.write_bytes(b"tampered")
    with pytest.raises(DataError, match="integrity"):
        store.read_verified_normalized(str(normalized["manifest_id"]), max_bytes=100)


def test_staging_metadata_resumes_exact_offset(tmp_path: Path) -> None:
    store = _store(tmp_path)
    first = store.begin_staging(
        provider="bybit", receipt_id="r_def", logical_name="funding.json", expected_bytes=6
    )
    store.append_staging(first, b"abc")
    resumed = store.resume_staging(first.staging_id)

    assert resumed.bytes_written == 3
    store.append_staging(resumed, b"def")
    assert store.resume_staging(first.staging_id).bytes_written == 6


def test_staging_lifecycle_lives_in_its_own_module(tmp_path: Path) -> None:
    store = _store(tmp_path)
    handle = store.begin_staging(
        provider="bybit", receipt_id="r_mod", logical_name="funding.json", expected_bytes=3
    )

    assert isinstance(store, StagingLifecycle)
    assert isinstance(handle, StagingHandle)
    assert StagingHandle.__module__ == "alpha_data.crypto.storage_staging"
    assert CryptoBulkStore.publish_staging is StagingLifecycle.publish_staging
    assert not hasattr(storage, "StagingHandle")


def test_staging_writes_publish_through_alpha_core_atomic(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    published: list[tuple[str, Path]] = []
    original_publish = storage_staging.publish
    original_write_text = storage_staging.write_text

    def recording_publish(path: Path, writer: Callable[[Path], object]) -> None:
        published.append(("publish", path))
        original_publish(path, writer)

    def recording_write_text(path: Path, content: str) -> None:
        published.append(("write_text", path))
        original_write_text(path, content)

    monkeypatch.setattr("alpha_data.crypto.storage_staging.publish", recording_publish)
    monkeypatch.setattr("alpha_data.crypto.storage_staging.write_text", recording_write_text)
    store = _store(tmp_path)
    handle = store.begin_staging(
        provider="bybit", receipt_id="r_atomic", logical_name="funding.json", expected_bytes=3
    )
    metadata = store.staging_root / handle.staging_id / "staging.json"
    assert json.loads(metadata.read_text(encoding="utf-8"))["staging_id"] == handle.staging_id
    assert not tuple(metadata.parent.glob("*.tmp"))
    handle = store.append_staging(handle, b"raw")
    source_inode = (metadata.parent / "payload.part").stat().st_ino
    manifest = store.publish_staging(handle, expected_sha256=hashlib.sha256(b"raw").hexdigest())
    destination = store.bulk_root / str(manifest["artifact_key"])

    assert published == [("write_text", metadata), ("publish", destination)]
    assert destination.read_bytes() == b"raw"
    assert destination.stat().st_ino == source_inode
    assert not tuple(destination.parent.glob("*.tmp"))


def test_storage_contract_rejects_invalid_configuration_and_staging_state(tmp_path: Path) -> None:
    bulk = tmp_path / "bulk"
    bulk.mkdir()
    common = {
        "bulk_root": bulk,
        "manifest_root": tmp_path / "manifests",
        "expected_volume_uuid": UUID,
        "volume_uuid": lambda _: UUID,
        "capacity": lambda _: Capacity(total_bytes=2_000_000, free_bytes=1_000_000),
        "minimum_free_bytes": 100,
    }
    for change, message in (
        ({"expected_volume_uuid": ""}, "UUID"),
        ({"reserve_fraction": 1.0}, "reserve fraction"),
        ({"minimum_free_bytes": -1}, "minimum free"),
    ):
        with pytest.raises(DataError, match=message):
            CryptoBulkStore(**(common | change))  # type: ignore[arg-type]
    store = CryptoBulkStore(**common)  # type: ignore[arg-type]
    with pytest.raises(DataError, match="required bulk bytes"):
        store.verify_ready(required_bytes=-1)
    for field, value in (("provider", "../bad"), ("receipt_id", ".."), ("logical_name", "a/b")):
        kwargs = {"provider": "bybit", "receipt_id": "r1", "logical_name": "data.json"}
        kwargs[field] = value
        with pytest.raises(DataError, match="invalid crypto storage"):
            store.begin_staging(expected_bytes=1, **kwargs)

    handle = store.begin_staging(
        provider="bybit", receipt_id="r1", logical_name="data.json", expected_bytes=3
    )
    with pytest.raises(DataError, match="non-empty"):
        store.append_staging(handle, b"")
    with pytest.raises(DataError, match="exceeds"):
        store.append_staging(handle, b"four")
    with pytest.raises(DataError, match="byte count"):
        store.resume_payload(handle, b"no")
    partial = store.append_staging(handle, b"a")
    with pytest.raises(DataError, match="prefix"):
        store.resume_payload(partial, b"bad")
    complete = store.resume_payload(partial, b"abc")
    assert store.resume_payload(complete, b"abc") == complete
    with pytest.raises(DataError, match="hash"):
        store.publish_staging(complete, expected_sha256="f" * 64)


def test_storage_manifest_and_derived_tamper_boundaries(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = _store(tmp_path)
    with pytest.raises(DataError, match="manifest id"):
        store.verify_manifest(None)
    with pytest.raises(DataError, match="unavailable"):
        store.verify_manifest("a" * 64)

    handle = store.begin_staging(
        provider="bybit", receipt_id="r_raw", logical_name="raw.json", expected_bytes=3
    )
    complete = store.append_staging(handle, b"raw")
    raw = store.publish_staging(complete, expected_sha256=hashlib.sha256(b"raw").hexdigest())
    with pytest.raises(DataError, match="non-empty"):
        store.publish_derived(
            b"", derived_kind="feature", input_manifest_ids=(str(raw["manifest_id"]),), metadata={}
        )
    with pytest.raises(DataError, match="normalized provider"):
        store.publish_derived(
            b"derived",
            derived_kind="feature",
            input_manifest_ids=(str(raw["manifest_id"]),),
            metadata={},
        )
    monkeypatch.setattr(
        store, "verify_manifest", lambda _manifest_id: {"artifact_kind": "normalized"}
    )
    with pytest.raises(DataError, match="finite JSON"):
        store.publish_derived(
            b"derived",
            derived_kind="feature",
            input_manifest_ids=(str(raw["manifest_id"]),),
            metadata={"bad": float("nan")},
        )


def test_derivative_event_publication_requires_immutable_case_scope(tmp_path: Path) -> None:
    store = _store(tmp_path)
    raw_handle = store.begin_staging(
        provider="bybit", receipt_id="r_event", logical_name="book.json", expected_bytes=3
    )
    raw_handle = store.append_staging(raw_handle, b"raw")
    raw = store.publish_staging(
        raw_handle,
        expected_sha256=hashlib.sha256(b"raw").hexdigest(),
    )
    payload = b"PAR1-event-book"
    digest = hashlib.sha256(payload).hexdigest()
    dataset = CryptoDatasetIdentityV1(
        provider="bybit",
        venue="bybit",
        market_type="linear",
        family="derivative_book_snapshots",
        instrument="BTCUSDT",
        base_asset="BTC",
        quote_asset="USDT",
        frequency="point_in_time_book",
        units="provider_native_price_quantity",
        timestamp_convention="provider_generation_utc",
    )
    quality = CryptoQualityReportV1(
        dataset_sha256=digest,
        method_version="crypto-quality-v1",
        state="qualified",
        failures=(),
        warnings=(),
        observed_start=datetime(2026, 8, 15, tzinfo=UTC),
        observed_end=datetime(2026, 8, 15, tzinfo=UTC),
        row_count=2,
        correction_lineage=(),
    )
    normalized = store.publish_normalized(
        payload,
        dataset=dataset,
        input_manifest_ids=(str(raw["manifest_id"]),),
        quality=quality,
    )
    assert "acquisition_scope" not in normalized


def test_staging_resumes_only_when_existing_prefix_matches_exact_payload(tmp_path: Path) -> None:
    store = _store(tmp_path)
    handle = store.begin_staging(
        provider="bybit", receipt_id="r_resume", logical_name="funding.json", expected_bytes=6
    )
    handle = store.append_staging(handle, b"abc")

    completed = store.resume_payload(handle, b"abcdef")
    assert completed.bytes_written == 6

    other = store.begin_staging(
        provider="bybit", receipt_id="r_wrong", logical_name="funding.json", expected_bytes=6
    )
    other = store.append_staging(other, b"abc")
    with pytest.raises(DataError, match="prefix"):
        store.resume_payload(other, b"abXdef")


def test_publication_recovers_when_internal_manifest_write_is_interrupted(tmp_path: Path) -> None:
    store = _store(tmp_path)
    handle = store.begin_staging(
        provider="binance", receipt_id="r_retry", logical_name="bars.csv", expected_bytes=3
    )
    handle = store.append_staging(handle, b"abc")
    store.manifest_root.parent.mkdir(parents=True)
    store.manifest_root.write_text("blocks directory creation", encoding="utf-8")

    with pytest.raises(DataError, match="internal manifest"):
        store.publish_staging(
            handle,
            expected_sha256="ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",
        )
    assert store.resume_staging(handle.staging_id).bytes_written == 3

    store.manifest_root.unlink()
    manifest = store.publish_staging(
        handle,
        expected_sha256="ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",
    )
    assert store.verify_manifest(manifest["manifest_id"]) == manifest


def test_tampered_staging_metadata_fails_before_publication(tmp_path: Path) -> None:
    store = _store(tmp_path)
    handle = store.begin_staging(
        provider="bybit", receipt_id="r_tamper", logical_name="options.json", expected_bytes=3
    )
    metadata = store.staging_root / handle.staging_id / "staging.json"
    raw = json.loads(metadata.read_text(encoding="utf-8"))
    raw["provider"] = "binance"
    metadata.write_text(json.dumps(raw), encoding="utf-8")

    with pytest.raises(DataError, match="identity"):
        store.resume_staging(handle.staging_id)


def test_staging_rejects_symlinked_payload(tmp_path: Path) -> None:
    store = _store(tmp_path)
    handle = store.begin_staging(
        provider="bybit", receipt_id="r_symlink", logical_name="options.json", expected_bytes=3
    )
    outside = tmp_path / "outside.part"
    outside.write_bytes(b"")
    payload = store.staging_root / handle.staging_id / "payload.part"
    payload.unlink()
    payload.symlink_to(outside)

    with pytest.raises(DataError, match="unsafe"):
        store.resume_staging(handle.staging_id)


def test_publication_rejects_symlinked_artifact_parent(tmp_path: Path) -> None:
    store = _store(tmp_path)
    handle = store.begin_staging(
        provider="bybit", receipt_id="r_parent", logical_name="options.json", expected_bytes=3
    )
    handle = store.append_staging(handle, b"raw")
    outside = tmp_path / "outside"
    outside.mkdir()
    raw_root = store.bulk_root / "raw"
    raw_root.mkdir()
    raw_root.joinpath("bybit").symlink_to(outside, target_is_directory=True)

    with pytest.raises(DataError, match="unsafe"):
        store.publish_staging(handle, expected_sha256=hashlib.sha256(b"raw").hexdigest())
    assert tuple(outside.iterdir()) == ()


def test_manifest_verification_rejects_symlinked_artifact(tmp_path: Path) -> None:
    store = _store(tmp_path)
    handle = store.begin_staging(
        provider="bybit", receipt_id="r_artifact", logical_name="options.json", expected_bytes=3
    )
    handle = store.append_staging(handle, b"raw")
    manifest = store.publish_staging(handle, expected_sha256=hashlib.sha256(b"raw").hexdigest())
    artifact = store.bulk_root / str(manifest["artifact_key"])
    outside = tmp_path / "outside.json"
    outside.write_bytes(b"raw")
    artifact.unlink()
    artifact.symlink_to(outside)

    with pytest.raises(DataError, match="unsafe"):
        store.verify_manifest(manifest["manifest_id"])


def test_cache_inventory_and_cleanup_are_confined_to_removable_cache(tmp_path: Path) -> None:
    store = _store(tmp_path)
    cache = store.bulk_root / "cache"
    cache.mkdir()
    (cache / "download.tmp").write_bytes(b"cache")
    protected = store.bulk_root / "raw" / "provider" / "receipt" / "data.json"
    protected.parent.mkdir(parents=True)
    protected.write_bytes(b"immutable")

    assert store.cache_size() == 5
    assert store.clean_cache() == 5
    assert store.cache_size() == 0
    assert protected.read_bytes() == b"immutable"


@pytest.mark.parametrize(
    "values",
    [
        {"expected_volume_uuid": ""},
        {"reserve_fraction": -0.1},
        {"reserve_fraction": 1.0},
        {"minimum_free_bytes": -1},
    ],
)
def test_storage_configuration_rejects_unsafe_values(
    tmp_path: Path, values: dict[str, object]
) -> None:
    with pytest.raises(DataError):
        CryptoBulkStore(
            bulk_root=tmp_path,
            manifest_root=tmp_path / "internal",
            **({"expected_volume_uuid": UUID} | values),  # type: ignore[arg-type]
        )


def test_storage_rejects_bad_offsets_components_and_payloads(tmp_path: Path) -> None:
    store = _store(tmp_path)
    with pytest.raises(DataError, match="required bulk bytes"):
        store.verify_ready(required_bytes=True)
    with pytest.raises(DataError, match="provider"):
        store.begin_staging(provider="../bad", receipt_id="r", logical_name="x", expected_bytes=1)

    handle = store.begin_staging(
        provider="binance", receipt_id="r_bounds", logical_name="bars", expected_bytes=3
    )
    with pytest.raises(DataError, match="non-empty"):
        store.append_staging(handle, b"")
    with pytest.raises(DataError, match="exceeds"):
        store.append_staging(handle, b"four")
    updated = store.append_staging(handle, b"a")
    with pytest.raises(DataError, match="stale"):
        store.append_staging(handle, b"b")
    with pytest.raises(DataError, match="incomplete"):
        store.publish_staging(updated, expected_sha256="a" * 64)


def test_manifest_errors_inventory_and_cache_cleanup(tmp_path: Path) -> None:
    store = _store(tmp_path)
    assert store.inventory() == ()
    assert store.clean_cache() == 0
    with pytest.raises(DataError, match="manifest id"):
        store.verify_manifest(123)
    with pytest.raises(DataError, match="unavailable"):
        store.verify_manifest("a" * 64)

    cache = store.bulk_root / "cache" / "nested"
    cache.mkdir(parents=True)
    cache.joinpath("a.bin").write_bytes(b"abc")
    assert store.clean_cache() == 3
    assert not cache.exists()


def test_metadata_inventory_checks_manifest_but_not_artifact_bytes(tmp_path: Path) -> None:
    store = _store(tmp_path)
    assert store.metadata_inventory() == ()
    manifest = store._publish_manifest(
        {
            "artifact_kind": "raw",
            "artifact_key": "absent.bin",
            "artifact_sha256": "a" * 64,
            "artifact_bytes": 1,
        }
    )
    assert store.metadata_inventory() == (manifest,)
    with pytest.raises(DataError, match="external artifact integrity"):
        store.inventory()
    path = store.manifest_root / f"{manifest['manifest_id']}.json"
    path.write_text(json.dumps({**manifest, "artifact_bytes": 2}))
    with pytest.raises(DataError, match="manifest integrity"):
        store.metadata_inventory()


def test_publish_rejects_hash_and_existing_artifact_collisions(tmp_path: Path) -> None:
    store = _store(tmp_path)
    handle = store.begin_staging(
        provider="binance", receipt_id="r_collision", logical_name="bars", expected_bytes=3
    )
    handle = store.append_staging(handle, b"abc")
    with pytest.raises(DataError, match="hash does not match"):
        store.publish_staging(handle, expected_sha256="a" * 64)

    destination = store.bulk_root / "raw/binance/r_collision/bars"
    destination.parent.mkdir(parents=True)
    destination.write_bytes(b"xyz")
    with pytest.raises(DataError, match="artifact identity collision"):
        store.publish_staging(
            handle,
            expected_sha256="ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",
        )


def test_macos_volume_uuid_uses_plist_and_redacts_failures(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    completed = subprocess.CompletedProcess(
        args=[], returncode=0, stdout=plistlib.dumps({"VolumeUUID": UUID.lower()}), stderr=b""
    )
    monkeypatch.setattr(subprocess, "run", lambda *args, **kwargs: completed)
    assert storage.macos_volume_uuid(tmp_path) == UUID

    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *args, **kwargs: subprocess.CompletedProcess(
            args=[], returncode=0, stdout=plistlib.dumps({}), stderr=b"secret"
        ),
    )
    with pytest.raises(DataError, match="no stable UUID"):
        storage.macos_volume_uuid(tmp_path)

    def failed(*args: object, **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        raise subprocess.CalledProcessError(1, "diskutil", stderr=b"private-path secret")

    monkeypatch.setattr(subprocess, "run", failed)
    with pytest.raises(DataError, match="unable to verify") as caught:
        storage.macos_volume_uuid(tmp_path)
    assert "private-path" not in str(caught.value)


def test_retirement_preserves_history_and_blocks_active_discovery(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = _store(tmp_path)
    handle = store.begin_staging(
        provider="bybit", receipt_id="retire", logical_name="a", expected_bytes=3
    )
    handle = store.append_staging(handle, b"raw")
    manifest = store.publish_staging(handle, expected_sha256=hashlib.sha256(b"raw").hexdigest())
    dataset = CryptoDatasetIdentityV1(
        provider="bybit",
        venue="bybit",
        market_type="linear",
        family="funding",
        instrument="BTCUSDT",
        base_asset="BTC",
        quote_asset="USDT",
        frequency="funding_interval",
        units="dimensionless_rate",
        timestamp_convention="provider_event_utc",
    )
    quality = CryptoQualityReportV1(
        dataset_sha256=hashlib.sha256(b"bad").hexdigest(),
        method_version="crypto-quality-v1",
        state="quarantined",
        failures=("duplicate_observation",),
        warnings=(),
        observed_start=datetime(2026, 1, 1, tzinfo=UTC),
        observed_end=datetime(2026, 1, 1, tzinfo=UTC),
        row_count=2,
        correction_lineage=(),
    )
    manifest = store.publish_normalized(
        b"bad", dataset=dataset, input_manifest_ids=(str(manifest["manifest_id"]),), quality=quality
    )
    ident = str(manifest["manifest_id"])
    # Retirement never changes canonical manifest or payload bytes.
    before = (store.manifest_root / f"{ident}.json").read_bytes()
    with monkeypatch.context() as patched:

        def interrupted(*args: object, **kwargs: object) -> None:
            raise OSError("interrupted publication")

        patched.setattr("alpha_data.crypto.storage.os.link", interrupted)
        with pytest.raises(OSError, match="interrupted"):
            store.retire_manifest(
                ident,
                reason="inactive_quarantined",
                audit_sha256="a" * 64,
                retired_at=datetime(2026, 10, 2, tzinfo=UTC),
            )
    assert store.retirement(ident) is None
    assert not tuple((store.manifest_root.parent / "retirements").glob(".retirement-*"))
    store.retire_manifest(
        ident,
        reason="inactive_quarantined",
        audit_sha256="a" * 64,
        retired_at=datetime(2026, 10, 2, tzinfo=UTC),
    )
    assert store.verify_manifest(ident) == manifest
    assert (store.manifest_root / f"{ident}.json").read_bytes() == before
    assert len(store.inventory()) == 1
    assert manifest in store.inventory(include_retired=True)
    assert len(store.metadata_inventory()) == 1
    assert manifest in store.metadata_inventory(include_retired=True)
    with pytest.raises(DataError, match="retired"):
        store.publish_derived(
            b"derived", derived_kind="test", input_manifest_ids=(ident,), metadata={}
        )
    with pytest.raises(DataError, match="retired"):
        store.require_active(ident)
    record = store.manifest_root.parent / "retirements" / f"{ident}.json"
    record.write_text("{}")
    with pytest.raises(DataError, match="retirement"):
        store.metadata_inventory()
