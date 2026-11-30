"""Analytics writers and execution-trace schemas live in their own modules, not in _artifacts."""

from __future__ import annotations

import polars as pl

from alpha_cli import _analytics_artifacts, _artifacts, _execution_trace_schemas

ANALYTICS_WRITERS = (
    "write_portfolio_analytics",
    "write_nulls",
    "write_trials",
    "write_propfirm_paths",
    "write_tradable_comparison",
)
TRACE_SCHEMAS = (
    "_TRADES_SCHEMA",
    "_TRACE_SCHEMA",
    "_DECISION_TRACE_SCHEMA",
    "_ORDER_TRACE_SCHEMA",
    "_FILL_TRACE_SCHEMA",
    "_PRETRADE_REJECTION_SCHEMA",
    "_INDICATOR_TRACE_SCHEMA",
    "_ANNOTATION_TRACE_SCHEMA",
)


def test_analytics_writers_live_in_their_own_module_with_no_shim() -> None:
    for name in ANALYTICS_WRITERS:
        writer = getattr(_analytics_artifacts, name)
        assert writer.__module__ == "alpha_cli._analytics_artifacts"
        assert not hasattr(_artifacts, name)
    assert vars(_analytics_artifacts)["publish_artifact"] is _artifacts.publish_artifact


def test_execution_trace_schemas_are_the_ones_artifacts_writes_with() -> None:
    for name in TRACE_SCHEMAS:
        schema = getattr(_execution_trace_schemas, name)
        assert schema and all(isinstance(dtype, pl.DataType) for dtype in schema.values())
        assert getattr(_artifacts, name) is schema
