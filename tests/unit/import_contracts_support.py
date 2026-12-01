"""A throwaway package tree checked by the real ``lint-imports`` with a contract from the repo.

The contract is read from the root ``pyproject.toml`` by name and its module names are swapped
(``alpha_`` becomes ``fixture_``), so a test proves the repo's own contract shape still goes red
on a fresh forbidden import under the installed import-linter.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tomllib
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]


def repo_contract(name: str) -> dict[str, Any]:
    """The import contract called ``name`` in the root ``pyproject.toml``; fails loud if absent."""
    config = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    matches = [c for c in config["tool"]["importlinter"]["contracts"] if c["name"] == name]
    if len(matches) != 1:
        raise LookupError(f"expected one import contract named {name!r}, found {len(matches)}")
    return dict(matches[0])


def _swap(module: str) -> str:
    if not module.startswith("alpha_"):
        raise ValueError(f"not an alpha_ module: {module!r}")
    return "fixture_" + module.removeprefix("alpha_")


def _toml_list(items: list[str]) -> str:
    return "[" + ", ".join(f'"{item}"' for item in items) + "]"


def write_fixture(
    tmp: Path,
    contract: dict[str, Any],
    *,
    imports: dict[str, str],
    ignore_imports: list[str] | None = None,
) -> Path:
    """Write one package per swapped module, the given imports, and a config holding ``contract``.

    ``imports`` maps a swapped package to the module its ``__init__`` imports. Returns the config.
    """
    if contract["type"] != "forbidden":
        raise ValueError(f"only forbidden contracts are copied here, got {contract['type']!r}")
    sources = [_swap(m) for m in contract["source_modules"]]
    forbidden = [_swap(m) for m in contract["forbidden_modules"]]
    packages = sorted(set(sources) | set(forbidden))
    for package in packages:
        (tmp / package).mkdir()
        body = f"import {imports[package]}\n" if package in imports else ""
        (tmp / package / "__init__.py").write_text(body, encoding="utf-8")
    lines = [
        "[tool.importlinter]",
        f"root_packages = {_toml_list(packages)}",
        "",
        "[[tool.importlinter.contracts]]",
        f'name = "{contract["name"]}"',
        'type = "forbidden"',
        f"source_modules = {_toml_list(sources)}",
        f"forbidden_modules = {_toml_list(forbidden)}",
    ]
    if ignore_imports is not None:
        lines.append(f"ignore_imports = {_toml_list(ignore_imports)}")
    config = tmp / "contracts.toml"
    config.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return config


def run_lint_imports(config: Path) -> subprocess.CompletedProcess[str]:
    """Run the installed ``lint-imports`` on ``config`` with the fixture tree on the import path."""
    executable = Path(sys.executable).parent / "lint-imports"
    env = {**os.environ, "PYTHONPATH": str(config.parent)}
    return subprocess.run(
        [str(executable), "--config", str(config), "--no-cache"],
        cwd=config.parent,
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
    )
