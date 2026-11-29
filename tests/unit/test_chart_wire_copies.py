"""The MCP chart output types and the web chart models keep the same wire keys."""

from __future__ import annotations

from typing import get_type_hints

import pytest

from alpha_mcp import _types as mcp_types
from alpha_web.api.models import charts as web_charts

CHART_PAIRS = [
    "ChartBar",
    "ChartTrade",
    "ChartTraceEvent",
    "ChartIndicator",
    "ChartAnnotationAnchor",
    "ChartAnnotation",
    "ChartFold",
    "ChartProvenance",
    "ChartTruncation",
    "ChartBundle",
]


def _mcp_keys(name: str) -> set[str]:
    return set(get_type_hints(getattr(mcp_types, f"{name}Out")))


def _web_keys(name: str) -> set[str]:
    model = getattr(web_charts, name)
    return {
        field.serialization_alias or field.alias or key for key, field in model.model_fields.items()
    }


def test_every_chart_pair_is_found() -> None:
    for name in CHART_PAIRS:
        assert hasattr(mcp_types, f"{name}Out"), f"MCP type {name}Out is missing"
        assert hasattr(web_charts, name), f"web model {name} is missing"


@pytest.mark.parametrize("name", CHART_PAIRS)
def test_chart_wire_keys_match(name: str) -> None:
    assert _mcp_keys(name) == _web_keys(name)
