"""The one SHA-256 and run-id pattern accept and reject what the five old copies did.

The expected column is written from the old behaviour of each copy (a fullmatch of
``[0-9a-f]{64}`` or ``[0-9a-f]{16}``), never computed from the new pattern.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, cast

import pytest

from alpha_cli import figure_cache, run_store
from alpha_cli._crypto_backfill import BackfillWindow, Ledger
from alpha_cli._crypto_backfill_evidence import verify_completed_window
from alpha_core import DataError
from alpha_core.ids import RUN_ID_RE, SHA256_RE
from alpha_data.crypto.contracts import CryptoQualityReportV1
from alpha_data.crypto.storage import CryptoBulkStore

_SHA = "0123456789abcdef" * 4
_RUN = "0123456789abcdef"

SHA256_TABLE: list[tuple[str, str, bool]] = [
    ("valid lower-case", _SHA, True),
    ("upper-case", _SHA.upper(), False),
    ("one char short", _SHA[:-1], False),
    ("one char long", _SHA + "0", False),
    ("trailing newline", _SHA + "\n", False),
    ("leading space", " " + _SHA, False),
    ("non-hex letter", _SHA[:-1] + "g", False),
    ("empty", "", False),
    ("16-hex run id", _RUN, False),
]

RUN_ID_TABLE: list[tuple[str, str, bool]] = [
    ("valid lower-case", _RUN, True),
    ("upper-case", _RUN.upper(), False),
    ("one char short", _RUN[:-1], False),
    ("one char long", _RUN + "0", False),
    ("trailing newline", _RUN + "\n", False),
    ("leading space", " " + _RUN, False),
    ("non-hex letter", _RUN[:-1] + "g", False),
    ("empty", "", False),
    ("64-hex sha256", _SHA, False),
]

_sha_rows = pytest.mark.parametrize(
    ("value", "accepted"),
    [(value, accepted) for _, value, accepted in SHA256_TABLE],
    ids=[name for name, _, _ in SHA256_TABLE],
)
_run_rows = pytest.mark.parametrize(
    ("value", "accepted"),
    [(value, accepted) for _, value, accepted in RUN_ID_TABLE],
    ids=[name for name, _, _ in RUN_ID_TABLE],
)


@_sha_rows
def test_sha256_pattern_fullmatch(value: str, accepted: bool) -> None:
    assert (SHA256_RE.fullmatch(value) is not None) is accepted


@_run_rows
def test_run_id_pattern_fullmatch(value: str, accepted: bool) -> None:
    assert (RUN_ID_RE.fullmatch(value) is not None) is accepted


@_run_rows
def test_run_store_valid_run_id(value: str, accepted: bool) -> None:
    assert run_store.valid_run_id(value) is accepted


@_run_rows
def test_figure_cache_validate_run_id(value: str, accepted: bool) -> None:
    if accepted:
        assert figure_cache.validate_run_id(value) == value
    else:
        with pytest.raises(DataError, match="invalid run id"):
            figure_cache.validate_run_id(value)


@_sha_rows
def test_crypto_contracts_sha_via_quality_report(value: str, accepted: bool) -> None:
    """Reaches ``contracts._sha`` through ``CryptoQualityReportV1(dataset_sha256=...)``."""

    def build() -> CryptoQualityReportV1:
        return CryptoQualityReportV1(
            dataset_sha256=value,
            method_version="v1",
            state="unverified",
            failures=(),
            warnings=(),
            observed_start=None,
            observed_end=None,
            row_count=0,
            correction_lineage=(),
        )

    if accepted:
        assert build().dataset_sha256 == value
    else:
        with pytest.raises(DataError, match="lowercase SHA-256"):
            build()


@_sha_rows
def test_backfill_evidence_manifest_id_via_verify_completed_window(
    value: str, accepted: bool
) -> None:
    """Reaches the check through ``verify_completed_window``; an unknown provider makes an
    accepted id stop at the next step, with a different error, before any store read."""
    with pytest.raises(DataError) as raised:
        verify_completed_window(
            cast(CryptoBulkStore, object()),  # never reached
            "BTCUSDT",
            BackfillWindow(None, None, None),
            {"state": "done", "manifest_id": value},
            provider="none",
            family="funding",
            category="linear",
            frequency="1h",
            quote="USDT",
            now=datetime(2026, 9, 10, tzinfo=UTC),
        )
    expected = "unsupported request identity" if accepted else "no verifiable manifest identity"
    assert expected in str(raised.value)


@_sha_rows
def test_backfill_inspection_manifest_id_via_inspect_backfill(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, value: str, accepted: bool
) -> None:
    """Reaches the check through ``inspect_backfill``: an accepted id is reported on its row."""
    import alpha_cli._crypto_backfill_inspection as inspection

    path = tmp_path / "ledger.json"
    Ledger.open(path, provider="bybit", family="funding", category="linear", frequency="1h").record(
        "BTCUSDT|2024-01-01T00:00:00Z|2024-03-01T00:00:00Z|None",
        {"state": "done", "manifest_id": value, "quality_state": "warning"},
    )

    def verify(*args: Any, **kwargs: Any) -> None:
        return None

    monkeypatch.setattr(inspection, "verify_completed_window", verify)
    report = inspection.inspect_backfill(
        provider="bybit",
        family="funding",
        symbols=["BTCUSDT"],
        quote="USDT",
        category="linear",
        frequency="1h",
        start=date(2024, 1, 1),
        end=date(2024, 3, 1),
        ledger_path=path,
        now=datetime(2026, 9, 10, tzinfo=UTC),
        max_ledger_bytes=10000,
        max_windows=20,
        max_verify_artifact_bytes=10000,
        load_store=lambda: cast(CryptoBulkStore, object()),  # never read: verify is stubbed
    )
    [row] = report["windows"]
    assert row["manifest_id"] == (value if accepted else None)
