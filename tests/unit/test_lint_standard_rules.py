"""Lint as law: the standard ruff rules in pyproject.toml catch a fresh violation.

Each rule is proven by behaviour: ruff runs with the repository config and no ``--select``, so the
test shows that pyproject.toml itself selects the rule. A fixture with a fresh violation lives in
pytest's tmp_path, outside the repository, so no recorded ignore matches it. A second run over the
repository shows every existing hit is recorded.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PYPROJECT = ROOT / "pyproject.toml"
REPO_PATHS = ("apps", "packages", "scripts", "tests", ".claude")


def _ruff_check(*paths: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "ruff",
            "check",
            "--no-cache",
            "--config",
            str(PYPROJECT),
            "--output-format",
            "concise",
            *paths,
        ],
        capture_output=True,
        text=True,
        cwd=ROOT,
        check=False,
    )


def test_ruff_flags_a_fresh_blind_except(tmp_path: Path) -> None:
    sample = tmp_path / "sample_blind_except.py"
    sample.write_text(
        "def risky() -> int:\n"
        "    try:\n"
        "        return int('x')\n"
        "    except Exception:\n"
        "        return 0\n",
        encoding="utf-8",
    )
    result = _ruff_check(str(sample))
    output = result.stdout + result.stderr
    assert result.returncode == 1, output
    assert "BLE001" in output, output


def test_repository_has_no_unrecorded_lint_hit() -> None:
    result = _ruff_check(*REPO_PATHS)
    output = result.stdout + result.stderr
    assert result.returncode == 0, output


ASSERT_FIXTURE = "def checked(value: int) -> int:\n    assert value > 0\n    return value\n"


def _ruff_check_stdin(filename: str, source: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "ruff",
            "check",
            "--no-cache",
            "--config",
            str(PYPROJECT),
            "--output-format",
            "concise",
            "--stdin-filename",
            filename,
            "-",
        ],
        input=source,
        capture_output=True,
        text=True,
        cwd=ROOT,
        check=False,
    )


def test_ruff_flags_a_fresh_product_assert(tmp_path: Path) -> None:
    sample = tmp_path / "sample_assert.py"
    sample.write_text(ASSERT_FIXTURE, encoding="utf-8")
    result = _ruff_check(str(sample))
    output = result.stdout + result.stderr
    assert result.returncode == 1, output
    assert "S101" in output, output


def test_tests_may_assert() -> None:
    import tomllib

    config = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))
    assert "S101" in config["tool"]["ruff"]["lint"]["per-file-ignores"]["tests/**"]
    result = _ruff_check_stdin("tests/unit/x.py", ASSERT_FIXTURE)
    assert result.returncode == 0, result.stdout + result.stderr


def test_a_new_assert_in_alpha_research_is_flagged() -> None:
    # The old research asserts are recorded file by file; the package glob must not exempt new ones.
    result = _ruff_check_stdin(
        "packages/alpha-research/src/alpha_research/_s101_fixture.py", ASSERT_FIXTURE
    )
    output = result.stdout + result.stderr
    assert result.returncode == 1, output
    assert "S101" in output, output


ENV_READ_FIXTURE = (
    "import os\n"
    "\n"
    "\n"
    "def read_config() -> tuple[str | None, str]:\n"
    "    return os.getenv('ALPHA_X'), os.environ['ALPHA_Y']\n"
)


def test_ruff_flags_a_fresh_environment_read(tmp_path: Path) -> None:
    sample = tmp_path / "sample_env_read.py"
    sample.write_text(ENV_READ_FIXTURE, encoding="utf-8")
    result = _ruff_check(str(sample))
    output = result.stdout + result.stderr
    assert result.returncode == 1, output
    assert "TID251" in output, output
    assert "`os.getenv` is banned" in output, output
    assert "`os.environ` is banned" in output, output
    assert "AlphaSettings" in output, output
