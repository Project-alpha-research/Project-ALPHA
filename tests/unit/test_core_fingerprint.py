"""``alpha_core.fingerprint``: the one homes of canonical JSON and file hashing pin their bytes."""

from __future__ import annotations

import hashlib
import json
import math
from datetime import UTC, datetime
from pathlib import Path

import pytest

from alpha_cli import artifact_contract
from alpha_cli.labels_cmds import _worker_fingerprint
from alpha_core.fingerprint import canonical_json, sha256_file
from alpha_data.adapters.yfinance_adapter import parse_yfinance_history
from alpha_data.ingest import store_fetch_result
from alpha_data.snapshot import create_snapshot, snapshot_manifest_hash
from alpha_data.store import ParquetStore
from tests.fixtures.yf_fixtures import aapl_like


def test_canonical_json_sorts_keys_at_every_depth_with_compact_separators() -> None:
    value = {"b": [3, {"z": 1, "a": None}], "a": {"y": "é", "x": 1.5}, "c": True}
    assert canonical_json(value) == (
        '{"a":{"x":1.5,"y":"\\u00e9"},"b":[3,{"a":null,"z":1}],"c":true}'
    )


@pytest.mark.parametrize("bad", [math.nan, math.inf, -math.inf])
def test_canonical_json_rejects_non_finite_numbers(bad: float) -> None:
    with pytest.raises(ValueError, match="not JSON compliant"):
        canonical_json({"value": [bad]})


@pytest.mark.parametrize("size", [0, 17, 1024 * 1024 + 3], ids=["empty", "small", "over-one-chunk"])
def test_sha256_file_matches_hashlib_over_the_same_bytes(size: int, tmp_path: Path) -> None:
    data = bytes(index % 251 for index in range(size))
    path = tmp_path / "blob.bin"
    path.write_bytes(data)
    assert sha256_file(path) == hashlib.sha256(data).hexdigest()


def test_sha256_file_lets_a_missing_path_raise_file_not_found(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        sha256_file(tmp_path / "absent.bin")


def test_artifact_contract_re_exports_the_one_home() -> None:
    assert artifact_contract.sha256_file is sha256_file
    assert "sha256_file" in artifact_contract.__all__


def _old_sha256(path: Path) -> str:
    """The private copies this one home replaced: SHA-256 over the whole read_bytes()."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_labels_worker_fingerprint_keeps_the_old_formula(tmp_path: Path) -> None:
    (tmp_path / "uv.lock").write_text("version = 1\n", encoding="utf-8")
    (tmp_path / "src" / "pkg").mkdir(parents=True)
    (tmp_path / "src" / "pkg" / "b.py").write_text("B = 2\n", encoding="utf-8")
    (tmp_path / "src" / "a.py").write_text("A = 1\n", encoding="utf-8")
    old = hashlib.sha256(_old_sha256(tmp_path / "uv.lock").encode())
    for relative in ("src/a.py", "src/pkg/b.py"):
        old.update(relative.encode())
        old.update(_old_sha256(tmp_path / relative).encode())
    assert _worker_fingerprint(tmp_path) == old.hexdigest()


def test_snapshot_digests_keep_the_old_formula(tmp_path: Path) -> None:
    store = ParquetStore(tmp_path / "work")
    store_fetch_result(store, parse_yfinance_history(aapl_like(), "AAPL"))
    store.write_provenance("AAPL", source="yfinance", adapter_version="1", parser_version="1")
    create_snapshot(
        store,
        tmp_path / "snaps",
        "snap1",
        ["AAPL"],
        source="yfinance",
        adapter_version="1",
        parser_version="1",
        created_at=datetime(2026, 6, 15, tzinfo=UTC),
    )
    snapshot = tmp_path / "snaps" / "snap1"
    entry = json.loads((snapshot / "manifest.json").read_text(encoding="utf-8"))["symbols"]["AAPL"]
    for kind in ("bars", "provenance"):
        assert entry[f"{kind}_sha256"] == _old_sha256(snapshot / entry[f"{kind}_file"])
    assert snapshot_manifest_hash(snapshot) == _old_sha256(snapshot / "manifest.json")
