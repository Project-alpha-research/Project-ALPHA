"""Packages with no explicit ``Any`` keep it that way: mypy fails on one.

``CLEAN_PACKAGES`` may only grow. Each is named (``<pkg>`` and ``<pkg>.*``) in a
``[[tool.mypy.overrides]]`` block of ``pyproject.toml`` with ``disallow_any_explicit = true``;
no module that has it at the merge base with ``origin/main`` may lose it. The rule:
docs/reference/invariants/engineering.md (Lint rules).
"""

import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[2]
PYPROJECT_REL = "pyproject.toml"
MAIN_REF = "origin/main"
CLEAN_PACKAGES = (
    "alpha_core",
    "alpha_patterns",
    "alpha_strategies",
    "alpha_backtest",
    "alpha_forecast",
)
EXPLICIT_ANY = 'Explicit "Any" is not allowed'


def _git(*args: str) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(["git", *args], cwd=ROOT, check=False, capture_output=True)


def explicit_any_modules(pyproject: bytes) -> set[str]:
    """Every module pattern in an override block that sets ``disallow_any_explicit = true``."""
    config = tomllib.loads(pyproject.decode())
    overrides = config.get("tool", {}).get("mypy", {}).get("overrides", [])
    found: set[str] = set()
    for block in overrides:
        if block.get("disallow_any_explicit") is not True:
            continue
        module = block["module"]
        found.update([module] if isinstance(module, str) else module)
    return found


def test_every_clean_package_disallows_explicit_any() -> None:
    configured = explicit_any_modules((ROOT / PYPROJECT_REL).read_bytes())
    missing = [
        name for pkg in CLEAN_PACKAGES for name in (pkg, f"{pkg}.*") if name not in configured
    ]
    assert not missing, f"no disallow_any_explicit override for: {missing}"


def test_explicit_any_list_never_shrinks_against_main() -> None:
    if _git("rev-parse", "--verify", "--quiet", MAIN_REF).returncode != 0:
        pytest.skip(f"no {MAIN_REF} to compare with")
    base = _git("merge-base", "HEAD", MAIN_REF)
    assert base.returncode == 0, base.stderr.decode(errors="replace")
    commit = base.stdout.decode().strip()
    shown = _git("show", f"{commit}:{PYPROJECT_REL}")
    assert shown.returncode == 0, shown.stderr.decode(errors="replace")
    dropped = explicit_any_modules(shown.stdout) - explicit_any_modules(
        (ROOT / PYPROJECT_REL).read_bytes()
    )
    assert not dropped, f"disallow_any_explicit removed for: {sorted(dropped)}"


def test_mypy_rejects_explicit_any_in_every_clean_package(tmp_path: Path) -> None:
    fixtures: list[str] = []
    for pkg in CLEAN_PACKAGES:
        (tmp_path / pkg).mkdir()
        (tmp_path / pkg / "__init__.py").write_text("")
        fixture = f"{pkg}/_fixture_any.py"
        (tmp_path / fixture).write_text("from typing import Any\n\n\ndef f(x: Any) -> None: ...\n")
        fixtures.append(fixture)
    run = subprocess.run(
        [
            sys.executable,
            "-m",
            "mypy",
            "--config-file",
            str(ROOT / PYPROJECT_REL),
            "--cache-dir",
            str(tmp_path / ".mypy_cache"),
            *fixtures,
        ],
        cwd=tmp_path,
        check=False,
        capture_output=True,
        text=True,
    )
    output = run.stdout + run.stderr
    assert run.returncode == 1, output
    lines = output.splitlines()
    unflagged = [
        fixture
        for fixture in fixtures
        if not any(line.startswith(fixture) and EXPLICIT_ANY in line for line in lines)
    ]
    assert not unflagged, f"explicit Any not flagged in {unflagged}:\n{output}"
