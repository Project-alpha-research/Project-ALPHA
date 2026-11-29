"""The Qlib worker keeps its own copies of the CLI contract constants.

The worker has its own lock and cannot import ``alpha_cli``, so only this test keeps the
copies equal. No product file is read as text: both sides are real imports.
"""

from __future__ import annotations

import importlib
from pathlib import Path
from typing import Any

import pytest

from alpha_cli import ml_contract as cli_contract

_WORKER_SRC = Path(__file__).resolve().parents[2] / "workers" / "qlib" / "src"

_PLAIN_CONSTANTS = [
    "CONTRACT_SCHEMA_VERSION",
    "SUPPORTED_CONTRACT_SCHEMA_VERSIONS",
    "MIN_SYMBOLS",
    "MIN_ALIGNED_SESSIONS",
    "MIN_LABEL_BOUNDARY_GAP_SESSIONS",
    "DECISION_CLOSE_OFFSET",
    "PANEL_COLUMNS",
    "PREDICTION_COLUMNS",
    "_REQUEST_FIELDS",
    "_FOLD_FIELDS",
]
_PATTERNS = ["_HASH", "_SYMBOL"]


@pytest.fixture
def worker(monkeypatch: pytest.MonkeyPatch) -> tuple[Any, Any]:
    monkeypatch.syspath_prepend(str(_WORKER_SRC))
    contract = importlib.import_module("alpha_qlib_worker.contract")
    tabular = importlib.import_module("alpha_qlib_worker.tabular_contract")
    return contract, tabular


@pytest.mark.parametrize("name", _PLAIN_CONSTANTS)
def test_worker_constant_equals_cli_copy(worker: tuple[Any, Any], name: str) -> None:
    assert getattr(worker[0], name) == getattr(cli_contract, name)


@pytest.mark.parametrize("name", _PATTERNS)
def test_worker_pattern_equals_cli_copy(worker: tuple[Any, Any], name: str) -> None:
    assert getattr(worker[0], name).pattern == getattr(cli_contract, name).pattern


def test_worker_parameter_rules_equal_cli_copies(worker: tuple[Any, Any]) -> None:
    contract, tabular = worker
    assert contract._MODEL_PARAMETER_RULES == cli_contract._MODEL_PARAMETER_RULES
    assert tabular.TABULAR_PARAMETER_RULES == cli_contract._TABULAR_PARAMETER_RULES
