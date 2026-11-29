"""List the product's Python files from git, so no worker virtualenv is ever scanned."""

from __future__ import annotations

import subprocess
from pathlib import Path

PRODUCT_GLOBS = (
    ":(glob)packages/*/src/**/*.py",
    ":(glob)apps/*/src/**/*.py",
    ":(glob)workers/**/*.py",
)


def product_python_files(root: Path, *globs: str) -> list[Path]:
    """Return the tracked and unignored files under ``root`` that match ``globs``, sorted.

    Fails loud outside a git folder: an empty list would let a guard pass without reading a file.
    """
    result = subprocess.run(
        [
            "git",
            "-C",
            str(root),
            "ls-files",
            "--cached",
            "--others",
            "--exclude-standard",
            "-z",
            "--",
            *(globs or PRODUCT_GLOBS),
        ],
        capture_output=True,
        check=False,
    )
    if result.returncode != 0:
        detail = result.stderr.decode(errors="replace").strip()
        raise RuntimeError(f"cannot list source files: {root} is not a usable git folder: {detail}")
    names = [n for n in result.stdout.decode().split("\0") if n]
    return sorted(p for p in (root / n for n in names) if p.is_file())
