"""The repo's alpha_cli layers contract goes red on a fresh import from a lower layer up.

The contract is copied from ``pyproject.toml`` by name with ``alpha_cli`` swapped for a fixture
package and its recorded ``ignore_imports`` emptied; the fixture tree is built from the module
names in its layers and recorded lines. An ignore line that matches no import is an error, so the
recorded list can only shrink. The coverage tests keep every command file and every underscore
module of ``alpha_cli`` inside the contract.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

from tests.unit.import_contracts_support import ROOT, repo_contract, run_lint_imports

CONTRACT = (
    "alpha_cli layers: command files above spine above toolbox and figures above core and store"
    " modules"
)
CLI = ROOT / "apps" / "alpha-cli" / "src" / "alpha_cli"


def _swap(module: str) -> str:
    assert module == "alpha_cli" or module.startswith("alpha_cli."), module
    return "fixture_cli" + module.removeprefix("alpha_cli")


def _contract() -> dict[str, Any]:
    contract = repo_contract(CONTRACT)
    assert contract["type"] == "layers"
    # No containers and no exhaustive option: the layers name full alpha_cli modules.
    assert set(contract) <= {"name", "type", "layers", "ignore_imports"}
    return contract


def _layers() -> list[list[str]]:
    """Each layer of the real contract, highest first, as its list of ``alpha_cli`` modules."""
    layers = _contract()["layers"]
    assert isinstance(layers, list)
    # ` : ` joins modules that may import each other; `|` would make them independent.
    assert not any("|" in layer for layer in layers)
    return [[name.strip() for name in layer.split(":")] for layer in layers]


def _recorded() -> list[str]:
    ignore_imports = _contract()["ignore_imports"]
    assert isinstance(ignore_imports, list)
    return ignore_imports


def _edge(line: str) -> tuple[str, str]:
    importer, imported = (part.strip() for part in line.split("->"))
    return importer, imported


def _write_module(tmp: Path, module: str, body: str = "") -> None:
    """Write ``module`` and its ancestors as packages; ``body`` goes in its ``__init__``."""
    directory = tmp
    for part in module.split("."):
        directory = directory / part
        directory.mkdir(exist_ok=True)
        init = directory / "__init__.py"
        if not init.exists():
            init.write_text("", encoding="utf-8")
    init = directory / "__init__.py"
    init.write_text(init.read_text(encoding="utf-8") + body, encoding="utf-8")


def _write_fixture(
    tmp: Path,
    *,
    imports: tuple[str, ...] = (),
    ignore_imports: tuple[str, ...] = (),
) -> Path:
    """Every module named in the contract, the given imports, and a config holding the contract.

    Each fixture keeps two legal imports: a command file imports a core module below it, and a
    command file imports another command file in its own layer.
    """
    layers = [[_swap(name) for name in layer] for layer in _layers()]
    for layer in layers:
        for module in layer:
            _write_module(tmp, module)
    for line in _recorded():
        for module in _edge(line):
            _write_module(tmp, _swap(module))
    top, bottom = layers[0], layers[-1]
    _write_module(tmp, top[0], f"import {bottom[0]}\nimport {top[1]}\n")
    for line in imports:
        importer, imported = _edge(line)
        _write_module(tmp, importer, f"import {imported}\n")
    lines = [
        "[tool.importlinter]",
        'root_packages = ["fixture_cli"]',
        "",
        "[[tool.importlinter.contracts]]",
        f"name = {json.dumps(CONTRACT)}",
        'type = "layers"',
        f"layers = {json.dumps([' : '.join(layer) for layer in layers])}",
        f"ignore_imports = {json.dumps(list(ignore_imports))}",
    ]
    config = tmp / "contracts.toml"
    config.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return config


def _report(result: subprocess.CompletedProcess[str]) -> str:
    """The lint-imports output with its line wraps undone."""
    return " ".join((result.stdout + result.stderr).split())


def _fresh_upward_import() -> str:
    """A core module that imports a command file: lowest layer up to the highest."""
    layers = _layers()
    return f"{_swap(layers[-1][0])} -> {_swap(layers[0][0])}"


def test_contract_is_kept_without_an_upward_import(tmp_path: Path) -> None:
    result = run_lint_imports(_write_fixture(tmp_path))

    assert result.returncode == 0, result.stdout + result.stderr
    assert f"{CONTRACT} KEPT" in _report(result)


def test_contract_breaks_on_a_fresh_upward_import(tmp_path: Path) -> None:
    fresh = _fresh_upward_import()

    result = run_lint_imports(_write_fixture(tmp_path, imports=(fresh,)))

    assert result.returncode == 1, result.stdout + result.stderr
    assert f"{CONTRACT} BROKEN" in _report(result)
    assert f"- {fresh} (l.1)" in _report(result)


def test_contract_breaks_on_a_fresh_upward_chain_through_an_unlisted_module(
    tmp_path: Path,
) -> None:
    layers = _layers()
    low, high = _swap(layers[-1][0]), _swap(layers[1][0])
    chain = (f"{low} -> fixture_cli.unlisted", f"fixture_cli.unlisted -> {high}")

    result = run_lint_imports(_write_fixture(tmp_path, imports=chain))

    assert result.returncode == 1, result.stdout + result.stderr
    assert f"{CONTRACT} BROKEN" in _report(result)
    assert f"{low} is not allowed to import {high}" in _report(result)


def test_recorded_ignore_lines_keep_the_old_imports(tmp_path: Path) -> None:
    recorded = tuple(_recorded())
    assert recorded, "the contract records its old upward imports"
    assert not any("*" in line for line in recorded), "recorded lines name modules in full"
    swapped = tuple(" -> ".join(_swap(module) for module in _edge(line)) for line in recorded)

    result = run_lint_imports(_write_fixture(tmp_path, imports=swapped, ignore_imports=swapped))

    assert result.returncode == 0, result.stdout + result.stderr


def test_stale_ignore_line_is_an_error(tmp_path: Path) -> None:
    stale = _fresh_upward_import()

    result = run_lint_imports(_write_fixture(tmp_path, ignore_imports=(stale,)))

    assert result.returncode == 1, result.stdout + result.stderr
    assert stale in _report(result)


def _layer_line(layer: list[str]) -> int:
    """The ``pyproject.toml`` line of the contract's layer that starts with ``layer[0]``."""
    lines = (ROOT / "pyproject.toml").read_text(encoding="utf-8").splitlines()
    start = next(i for i, line in enumerate(lines) if json.dumps(CONTRACT) in line)
    return next(i for i in range(start, len(lines)) if layer[0] in lines[i]) + 1


def _missing(names: set[str], layer: list[str], which: str) -> str:
    return (
        f"add {sorted(names)} to the {which} layer of the contract {CONTRACT!r} at "
        f"pyproject.toml line {_layer_line(layer)}"
    )


def test_every_command_file_is_in_the_top_layer() -> None:
    top = _layers()[0]
    files = {f"alpha_cli.{path.stem}" for path in CLI.glob("*_cmds.py")}
    assert files, CLI

    missing = files - set(top)

    assert not missing, _missing(missing, top, "first (command files)")
    assert all(name.endswith("_cmds") for name in top)


def test_every_underscore_module_is_in_the_bottom_layer() -> None:
    bottom = _layers()[-1]
    files = {
        f"alpha_cli.{path.stem}" for path in CLI.glob("_*.py") if not path.stem.startswith("__")
    }
    assert files, CLI

    missing = files - set(bottom)

    assert not missing, _missing(missing, bottom, "last (core and store modules)")
