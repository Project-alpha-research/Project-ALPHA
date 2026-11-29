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
