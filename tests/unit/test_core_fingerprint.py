"""``alpha_core.fingerprint``: the one homes of canonical JSON and file hashing pin their bytes."""

from __future__ import annotations

import hashlib
import math
from pathlib import Path

import pytest

from alpha_core.fingerprint import canonical_json, sha256_file


def test_canonical_json_sorts_keys_at_every_depth_with_compact_separators() -> None:
    value = {"b": [3, {"z": 1, "a": None}], "a": {"y": "é", "x": 1.5}, "c": True}
    assert canonical_json(value) == (
        '{"a":{"x":1.5,"y":"\\u00e9"},"b":[3,{"a":null,"z":1}],"c":true}'
    )


@pytest.mark.parametrize("bad", [math.nan, math.inf, -math.inf])
def test_canonical_json_rejects_non_finite_numbers(bad: float) -> None:
    with pytest.raises(ValueError, match="not JSON compliant"):
        canonical_json({"value": [bad]})


@pytest.mark.parametrize("size", [0, 5, (1 << 21) + 7], ids=["empty", "small", "over-one-chunk"])
def test_sha256_file_equals_sha256_of_the_same_bytes(tmp_path: Path, size: int) -> None:
    data = bytes(index % 251 for index in range(size))
    path = tmp_path / "file.bin"
    path.write_bytes(data)
    assert sha256_file(path) == hashlib.sha256(data).hexdigest()


def test_sha256_file_fails_loud_on_a_missing_file(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        sha256_file(tmp_path / "missing.bin")
