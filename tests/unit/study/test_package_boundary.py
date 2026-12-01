"""Mechanical checks for the empty alpha-study package seam."""

from __future__ import annotations

import inspect
import tomllib
from pathlib import Path

import pytest

import alpha_study
from tests.unit.import_contracts_support import repo_contract, run_lint_imports, write_fixture

ROOT = Path(__file__).parents[3]
STUDY_CONTRACT = "alpha_study composes only research-plane primitives"


@pytest.mark.parametrize("target", ["fixture_data", "fixture_patterns"])
def test_study_contract_breaks_on_a_data_or_patterns_import(tmp_path: Path, target: str) -> None:
    config = write_fixture(
        tmp_path, repo_contract(STUDY_CONTRACT), imports={"fixture_study": target}
    )

    result = run_lint_imports(config)

    assert result.returncode == 1, result.stdout + result.stderr
    assert f"fixture_study -> {target}" in result.stdout


def test_empty_package_exports_version_without_runtime_composition() -> None:
    source = inspect.getsource(alpha_study)

    assert alpha_study.__version__ == "1.0.0"
    assert "alpha_cli" not in source
    assert "alpha_mcp" not in source
    assert "alpha_web" not in source
    assert "alpha_strategies" not in source
    assert "alpha_backtest" not in source
    assert "alpha_validation" not in source


def test_package_metadata_declares_only_approved_composition_inputs() -> None:
    metadata = tomllib.loads((ROOT / "packages" / "alpha-study" / "pyproject.toml").read_text())

    assert metadata["project"]["name"] == "alpha-study"
    assert metadata["project"]["version"] == "1.0.0"
    assert set(metadata["project"]["dependencies"]) == {
        "alpha-core",
        "alpha-research",
    }
