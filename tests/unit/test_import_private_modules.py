"""The repo's private_modules contract goes red on a fresh outside import of an underscore module.

The contract is copied from ``pyproject.toml`` by name with its recorded ``ignore_imports``
emptied; the fixture tree is built from the module names in those recorded lines, swapped from
``alpha_`` to ``fixture_``. An ignore line that matches no import is an error, so the recorded
list can only shrink.
"""

from __future__ import annotations

import json
from pathlib import Path

from tests.unit.import_contracts_support import repo_contract, run_lint_imports

CONTRACT = "underscore modules stay in their parent package"
FRESH = "fixture_cli.fresh -> fixture_research._arrays"


def _swap(module: str) -> str:
    assert module.startswith("alpha_"), module
    return "fixture_" + module.removeprefix("alpha_")


def _recorded_edges() -> list[tuple[str, str]]:
    """The contract's recorded ``importer -> imported`` lines, swapped to fixture names."""
    contract = repo_contract(CONTRACT)
    assert contract["type"] == "private_modules"
    # No packages_with_private_modules: the private modules of every root package are checked.
    assert set(contract) <= {"name", "type", "ignore_imports"}
    edges = []
    for line in contract["ignore_imports"]:
        importer, imported = (part.strip() for part in line.split("->"))
        edges.append((_swap(importer), _swap(imported)))
    return edges


def _write_module(tmp: Path, module: str, body: str = "") -> None:
    """Write ``module`` as a plain module, each of its ancestors as a package."""
    *packages, leaf = module.split(".")
    directory = tmp
    for package in packages:
        directory = directory / package
        directory.mkdir(exist_ok=True)
        init = directory / "__init__.py"
        if not init.exists():
            init.write_text("", encoding="utf-8")
    path = directory / f"{leaf}.py"
    path.write_text(path.read_text(encoding="utf-8") + body if path.exists() else body, "utf-8")


def _write_fixture(
    tmp: Path,
    *,
    imports: tuple[str, ...] = (),
    ignore_imports: tuple[str, ...] = (),
) -> Path:
    """Every module named in the recorded lines, plus ``imports`` written as real imports.

    Each fixture also keeps one legal import: a sibling inside the parent package of a private
    module imports it.
    """
    edges = _recorded_edges()
    assert edges, "the contract records its old cross-package private imports"
    for importer, imported in edges:
        _write_module(tmp, importer)
        _write_module(tmp, imported)
    _write_module(tmp, "fixture_research.public", "import fixture_research._arrays\n")
    for line in imports:
        importer, imported = (part.strip() for part in line.split("->"))
        _write_module(tmp, importer, f"import {imported}\n")
    packages = sorted({module.split(".")[0] for edge in edges for module in edge})
    lines = [
        "[tool.importlinter]",
        f"root_packages = {json.dumps(packages)}",
        "",
        "[[tool.importlinter.contracts]]",
        f"name = {json.dumps(CONTRACT)}",
        'type = "private_modules"',
        f"ignore_imports = {json.dumps(list(ignore_imports))}",
    ]
    config = tmp / "contracts.toml"
    config.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return config


def test_contract_is_kept_without_a_cross_package_private_import(tmp_path: Path) -> None:
    result = run_lint_imports(_write_fixture(tmp_path))

    assert result.returncode == 0, result.stdout + result.stderr
    assert f"{CONTRACT} KEPT" in result.stdout


def test_contract_breaks_on_a_fresh_cross_package_private_import(tmp_path: Path) -> None:
    result = run_lint_imports(_write_fixture(tmp_path, imports=(FRESH,)))

    assert result.returncode == 1, result.stdout + result.stderr
    assert f"{CONTRACT} BROKEN" in result.stdout
    assert f"- {FRESH} (l.1)" in result.stdout


def test_recorded_ignore_lines_keep_the_old_imports(tmp_path: Path) -> None:
    recorded = tuple(f"{importer} -> {imported}" for importer, imported in _recorded_edges())

    result = run_lint_imports(_write_fixture(tmp_path, imports=recorded, ignore_imports=recorded))

    assert result.returncode == 0, result.stdout + result.stderr


def test_stale_ignore_line_is_an_error(tmp_path: Path) -> None:
    result = run_lint_imports(_write_fixture(tmp_path, ignore_imports=(FRESH,)))

    assert result.returncode == 1, result.stdout + result.stderr
    assert FRESH in result.stdout + result.stderr
