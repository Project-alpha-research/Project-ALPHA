"""``alpha_core.fingerprint.canonical_json``: the one home of canonical JSON pins its bytes."""

from __future__ import annotations

import math

import pytest

from alpha_core.fingerprint import canonical_json


def test_canonical_json_sorts_keys_at_every_depth_with_compact_separators() -> None:
    value = {"b": [3, {"z": 1, "a": None}], "a": {"y": "é", "x": 1.5}, "c": True}
    assert canonical_json(value) == (
        '{"a":{"x":1.5,"y":"\\u00e9"},"b":[3,{"a":null,"z":1}],"c":true}'
    )


@pytest.mark.parametrize("bad", [math.nan, math.inf, -math.inf])
def test_canonical_json_rejects_non_finite_numbers(bad: float) -> None:
    with pytest.raises(ValueError, match="not JSON compliant"):
        canonical_json({"value": [bad]})
