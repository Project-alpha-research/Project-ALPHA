"""Canonical JSON: the one home for the sorted, compact encoding that identities hash."""

from __future__ import annotations

import json


def canonical_json(value: object) -> str:
    """Encode ``value`` with sorted keys and compact separators; NaN and infinity fail loud."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
