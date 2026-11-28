"""The four ruff function-limit rules run at the strict limits through the real config."""

from __future__ import annotations

import subprocess
import sys

from tests.unit.ruff_limits_support import LIMIT_CODES, REPO_ROOT, ruff_limit_codes


def _args_function(count: int) -> str:
    return f"def f({', '.join(f'a{i}' for i in range(count))}):\n    return 0\n"


def _branches_function(count: int) -> str:
    body = "".join(f"    if x == {i}:\n        pass\n" for i in range(count - 1))
    body += "    else:\n        pass\n"
    return f"def f(x):\n{body}"


def _statements_function(count: int) -> str:
    return "def f():\n" + "    x = 1\n" * count


def _nested_function(count: int) -> str:
    # Each nested def adds one to the McCabe number but adds no branch.
    return "def f():\n" + "".join(f"    def g{i}():\n        return {i}\n" for i in range(count))


def test_complexity_16_reports_c901_and_15_does_not() -> None:
    assert ruff_limit_codes(_nested_function(15)) == ["C901"]
    assert ruff_limit_codes(_nested_function(14)) == []


def test_nine_arguments_report_plr0913_and_eight_do_not() -> None:
    assert ruff_limit_codes(_args_function(9)) == ["PLR0913"]
    assert ruff_limit_codes(_args_function(8)) == []


def test_thirteen_branches_report_plr0912_and_twelve_do_not() -> None:
    assert ruff_limit_codes(_branches_function(13)) == ["PLR0912"]
    assert ruff_limit_codes(_branches_function(12)) == []


def test_eighty_one_statements_report_plr0915_and_eighty_do_not() -> None:
    assert ruff_limit_codes(_statements_function(81)) == ["PLR0915"]
    assert ruff_limit_codes(_statements_function(80)) == []


def test_repository_passes_the_four_rules() -> None:
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "ruff",
            "check",
            "--config",
            "pyproject.toml",
            "--select",
            LIMIT_CODES,
            "--extend-exclude",
            "workers",
            ".",
        ],
        capture_output=True,
        text=True,
        cwd=REPO_ROOT,
        check=False,
    )
    assert proc.returncode == 0, proc.stdout
