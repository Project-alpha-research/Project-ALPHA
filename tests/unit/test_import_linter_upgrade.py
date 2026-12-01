"""import-linter is at least 2.17 (so the private_modules contract type exists) and still bites.

A forbidden contract copied from the repo goes red on a fresh forbidden import, and an
``ignore_imports`` line that matches no import is an error, so the recorded lists can only shrink.
"""

from __future__ import annotations

from importlib import metadata
from pathlib import Path

from tests.unit.import_contracts_support import repo_contract, run_lint_imports, write_fixture

CORE_CONTRACT = "alpha_core imports nothing internal"


def _release(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split(".")[:2])


def test_installed_import_linter_is_at_least_2_17() -> None:
    assert _release(metadata.version("import-linter")) >= (2, 17)


def test_copied_contract_is_kept_on_a_clean_fixture(tmp_path: Path) -> None:
    config = write_fixture(tmp_path, repo_contract(CORE_CONTRACT), imports={})

    result = run_lint_imports(config)

    assert result.returncode == 0, result.stdout + result.stderr
    assert "1 kept, 0 broken" in result.stdout


def test_copied_contract_breaks_on_a_fresh_forbidden_import(tmp_path: Path) -> None:
    config = write_fixture(
        tmp_path, repo_contract(CORE_CONTRACT), imports={"fixture_core": "fixture_data"}
    )

    result = run_lint_imports(config)

    assert result.returncode == 1, result.stdout + result.stderr
    assert "BROKEN" in result.stdout
    assert "fixture_core -> fixture_data" in result.stdout


def test_stale_ignore_imports_line_is_an_error(tmp_path: Path) -> None:
    config = write_fixture(
        tmp_path,
        repo_contract(CORE_CONTRACT),
        imports={},
        ignore_imports=["fixture_core -> fixture_data"],
    )

    result = run_lint_imports(config)

    assert result.returncode == 1, result.stdout + result.stderr
    assert "fixture_core -> fixture_data" in result.stdout + result.stderr
