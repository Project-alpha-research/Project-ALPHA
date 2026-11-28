"""Run ruff's four function-limit rules on a text through the real repository config."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
LIMIT_CODES = "C901,PLR0913,PLR0912,PLR0915"
FIXTURE_PATH = "packages/alpha-core/src/alpha_core/_ruff_limit_fixture.py"


def ruff_limit_codes(text: str, path: str = FIXTURE_PATH) -> list[str]:
    """Return the sorted limit codes ruff reports for ``text`` as if it lived at ``path``."""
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
            "--output-format",
            "json",
            "--stdin-filename",
            path,
            "-",
        ],
        input=text,
        capture_output=True,
        text=True,
        cwd=REPO_ROOT,
        check=False,
    )
    if proc.returncode not in (0, 1):
        raise RuntimeError(f"ruff failed: {proc.stderr}")
    return sorted({hit["code"] for hit in json.loads(proc.stdout)})
