"""No tracked ``docs/reference`` page holds an absolute path on one machine.

Reference pages state rules that hold on any machine; where the data lives on the Dell belongs in
the operations runbooks (for example ``docs/operations/alpaca-stock-data.md``).
"""

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).parents[2]
REFERENCE_DIR = "docs/reference"
MACHINE_PATH = re.compile(r"(?<![\w.])/(?:home|Users)/[\w.-]+")


def machine_paths(text: str) -> list[str]:
    """Each absolute home-directory path in ``text``."""
    return MACHINE_PATH.findall(text)


def test_reference_pages_hold_no_machine_path() -> None:
    listed = subprocess.run(
        ["git", "ls-files", "-z", "--", REFERENCE_DIR], cwd=ROOT, capture_output=True, check=True
    )
    names = [name for name in listed.stdout.decode("utf-8").split("\0") if name.endswith(".md")]
    assert names, f"{REFERENCE_DIR} has no tracked Markdown pages"
    errors = [
        f"{name}: {found}"
        for name in names
        for found in machine_paths((ROOT / name).read_text(encoding="utf-8"))
    ]
    assert not errors, "write the path in words and keep it in docs/operations:\n" + "\n".join(
        errors
    )


def test_machine_paths_finds_home_directories_only() -> None:
    assert machine_paths("in `/home/someone/data` first") == ["/home/someone"]
    assert machine_paths("on a Mac /Users/someone/x") == ["/Users/someone"]
    assert machine_paths("the data directory (`ALPHA_DATA_DIR`)") == []
    assert machine_paths("see ../../home/page.md and https://example.org/home/x") == []
