"""Fail a pull request that changes a protected file without the owner's label.

GitHub's checks are the only judge of a change. This check keeps the judge honest: a change to
the guard tests, the workflows, the gate scripts or the lock file needs the owner's yes, given as
the label `owner-approved` on the pull request. Only the owner sets that label.
Use (in CI): python3 scripts/protected_paths.py <base sha>   with LABELS as a JSON list.
Standard library only. On a push or in the merge queue there is no pull request: it passes.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys

LABEL = "owner-approved"
# A path that starts with one of these is protected.
PROTECTED = (
    "tests/bias_guards/",
    "tests/oracles/",
    "tests/holdout/",
    ".github/",
    "scripts/gate",
    "scripts/protected_paths.py",
    "uv.lock",
)


def protected(changed: list[str]) -> list[str]:
    """The changed paths that need the owner's label, sorted."""
    return sorted(path for path in changed if path.startswith(PROTECTED))


def main(argv: list[str]) -> int:
    if os.environ.get("GITHUB_EVENT_NAME", "pull_request") != "pull_request":
        print("protected-paths: no pull request here; nothing to check")
        return 0
    done = subprocess.run(
        ["git", "diff", "--name-only", "--no-renames", f"{argv[0]}...HEAD"],
        check=True,
        capture_output=True,
        text=True,
    )
    hits = protected(done.stdout.splitlines())
    labels = json.loads(os.environ.get("LABELS") or "[]")
    if not hits:
        print("protected-paths: no protected file is changed")
        return 0
    print("protected-paths: this pull request changes protected files:")
    print("\n".join(f"  {path}" for path in hits))
    if LABEL in labels:
        print(f"protected-paths: the label `{LABEL}` is set; the owner approved it")
        return 0
    print(f"protected-paths: FAILED. Only the owner may approve this: add the label `{LABEL}`.")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
