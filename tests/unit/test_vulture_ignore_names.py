"""Guard dead code: vulture at confidence 90 passes the repository with today's names ignored.

The installed vulture runs with the real ``[tool.vulture]`` table of ``pyproject.toml``. At 90 it
finds unused arguments, variables and unreachable code, not unused functions or classes. Today's
findings are recorded by name in ``ignore_names``, which only shrinks: a name no longer found
must leave the list. The rule: docs/reference/invariants/engineering.md (Dead code (vulture)).
"""

import json
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[2]
CONFIDENCE = 90
FOUND_NO_DEAD_CODE = 0
FOUND_DEAD_CODE = 3


def _config() -> dict[str, object]:
    table = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["tool"]
    config = table["vulture"]
    assert isinstance(config, dict)
    return config


def _ignore_names() -> list[str]:
    names = _config()["ignore_names"]
    assert isinstance(names, list) and all(isinstance(name, str) for name in names)
    return names


def _write_config(folder: Path, **changes: object) -> Path:
    """A pyproject.toml in ``folder`` holding a copy of the real table with ``changes`` applied."""
    config = {**_config(), **changes}
    path = folder / "pyproject.toml"
    path.write_text(
        "[tool.vulture]\n"
        + "".join(f"{key} = {json.dumps(value)}\n" for key, value in config.items()),
        encoding="utf-8",
    )
    return path


def _vulture(*args: str) -> subprocess.CompletedProcess[str]:
    """Run the installed vulture from the repository root, so it reads pyproject.toml there."""
    exe = shutil.which("vulture", path=str(Path(sys.executable).parent)) or shutil.which("vulture")
    if exe is None:
        pytest.skip("the vulture executable is missing: run `uv sync --locked` to install it")
    return subprocess.run(
        [exe, *args], cwd=ROOT, check=False, capture_output=True, text=True, timeout=300
    )


def test_config_holds_the_fixed_confidence() -> None:
    assert _config()["min_confidence"] == CONFIDENCE, (
        f"[tool.vulture] min_confidence must stay {CONFIDENCE}; changing it is an owner step"
    )
    names = _ignore_names()
    assert names == sorted(set(names)), "[tool.vulture] ignore_names must be sorted and unique"


def test_repository_has_no_new_dead_code() -> None:
    result = _vulture()
    assert result.returncode == FOUND_NO_DEAD_CODE, result.stdout[-4000:] + result.stderr


def test_an_unused_argument_and_unreachable_code_fail_and_are_named(tmp_path: Path) -> None:
    code = tmp_path / "code"
    code.mkdir()
    (code / "fixture.py").write_text(
        "def finish(value, fresh_unused_arg):\n    return value\n    print(value)\n",
        encoding="utf-8",
    )
    config = _write_config(tmp_path, paths=[str(code)])
    result = _vulture("--config", str(config))
    assert result.returncode == FOUND_DEAD_CODE, result.stdout + result.stderr
    assert "'fresh_unused_arg'" in result.stdout, result.stdout
    assert "unreachable code after 'return'" in result.stdout, result.stdout


def test_every_ignored_name_is_still_found(tmp_path: Path) -> None:
    """A name vulture no longer reports must leave ignore_names: the list only shrinks."""
    config = _write_config(tmp_path, ignore_names=[])
    result = _vulture("--config", str(config))
    assert result.returncode in (FOUND_NO_DEAD_CODE, FOUND_DEAD_CODE), result.stderr
    found = set(re.findall(r"unused \w+ '([^']+)'", result.stdout))
    stale = sorted(set(_ignore_names()) - found)
    assert not stale, (
        f"vulture no longer finds {stale}: remove them from [tool.vulture] ignore_names"
    )
