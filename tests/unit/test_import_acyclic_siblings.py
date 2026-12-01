"""The repo's acyclic_siblings contract goes red on a fresh cycle between sibling modules.

The contract is copied from ``pyproject.toml`` by name with its root packages swapped for a
fixture tree and its recorded ``ignore_imports`` emptied. An ignore line that matches no import
is an error, so the recorded list can only shrink.
"""

from __future__ import annotations

import json
from pathlib import Path

from tests.unit.import_contracts_support import repo_contract, run_lint_imports

CONTRACT = "sibling modules form no import cycles"


def _write_fixture(tmp: Path, *, cycle: bool = False, ignore_imports: tuple[str, ...] = ()) -> Path:
    """One fixture package per contract ancestor; in each, sibling ``one`` imports ``two``.

    With ``cycle``, ``fixture_cli.two`` imports ``fixture_cli.one`` back.
    """
    contract = repo_contract(CONTRACT)
    assert contract["type"] == "acyclic_siblings"
    assert set(contract) <= {"name", "type", "ancestors", "ignore_imports"}
    packages = ["fixture_" + name.removeprefix("alpha_") for name in contract["ancestors"]]
    assert "fixture_cli" in packages
    for package in packages:
        (tmp / package).mkdir()
        (tmp / package / "__init__.py").write_text("", encoding="utf-8")
        (tmp / package / "one.py").write_text(f"import {package}.two\n", encoding="utf-8")
        back = f"import {package}.one\n" if cycle and package == "fixture_cli" else ""
        (tmp / package / "two.py").write_text(back, encoding="utf-8")
    lines = [
        "[tool.importlinter]",
        f"root_packages = {json.dumps(packages)}",
        "",
        "[[tool.importlinter.contracts]]",
        f"name = {json.dumps(contract['name'])}",
        f"type = {json.dumps(contract['type'])}",
        f"ancestors = {json.dumps(packages)}",
        f"ignore_imports = {json.dumps(list(ignore_imports))}",
    ]
    config = tmp / "contracts.toml"
    config.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return config


def test_contract_is_kept_without_a_cycle(tmp_path: Path) -> None:
    result = run_lint_imports(_write_fixture(tmp_path))

    assert result.returncode == 0, result.stdout + result.stderr
    assert f"{CONTRACT} KEPT" in result.stdout


def test_contract_breaks_on_a_fresh_sibling_cycle(tmp_path: Path) -> None:
    result = run_lint_imports(_write_fixture(tmp_path, cycle=True))

    assert result.returncode == 1, result.stdout + result.stderr
    assert f"{CONTRACT} BROKEN" in result.stdout
    assert "No cycles are allowed in fixture_cli." in result.stdout


def test_recorded_ignore_line_keeps_an_old_cycle(tmp_path: Path) -> None:
    config = _write_fixture(
        tmp_path, cycle=True, ignore_imports=("fixture_cli.two -> fixture_cli.one",)
    )

    result = run_lint_imports(config)

    assert result.returncode == 0, result.stdout + result.stderr


def test_stale_ignore_line_is_an_error(tmp_path: Path) -> None:
    config = _write_fixture(tmp_path, ignore_imports=("fixture_cli.two -> fixture_cli.one",))

    result = run_lint_imports(config)

    assert result.returncode == 1, result.stdout + result.stderr
    assert "fixture_cli.two -> fixture_cli.one" in result.stdout + result.stderr
