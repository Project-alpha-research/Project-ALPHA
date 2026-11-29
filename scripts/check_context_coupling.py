"""A change that deletes or renames a file must also change the context pages that name it.

Usage: ``uv run python scripts/check_context_coupling.py [--base REF]``

The comparison base resolves as ``gate.py check`` resolves it
(``gate_components.comparison_context``: ``--base``, else ``ALPHA_GATE_BASE``, else
``origin/main``; then the merge base with HEAD). The change is
``git diff -M --name-status --diff-filter=DR <merge base>``, the working tree included.

For each deleted or renamed old path, the context pages at the base (the scope of
``tests/unit/test_context_names_exist.py``) that name it must be changed in the same diff. A page
names a path when its text holds the full path (code span, link or plain text), when a relative
link on it resolves to the path, or when it holds the file name alone and no other file tracked at
the base has that name. Edits never require a page edit, and front matter ``sources:`` globs are
not read.

Exit 0: nothing to say. Exit 1: one line per page to update. Exit 2: no comparison base, or git
failed.
"""

from __future__ import annotations

import argparse
import posixpath
import re
import subprocess
import sys
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import gate
import gate_components

_LINK = re.compile(r"\]\(\s*<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\s*\)")


@dataclass(frozen=True)
class Removal:
    """One deleted (``new`` None) or renamed path in the change."""

    old: str
    new: str | None

    def verb(self) -> str:
        return "deletes" if self.new is None else f"renames to {self.new}"


def _scope() -> Callable[[str], bool]:
    """The page scope of the names test, imported so the two never drift apart."""
    root = str(Path(__file__).resolve().parents[1])
    if root not in sys.path:
        sys.path.insert(0, root)
    from tests.unit.test_context_names_exist import in_scope

    return in_scope


def removals(name_status: str) -> list[Removal]:
    """Deleted and renamed paths from ``git diff -M --name-status -z --diff-filter=DR``."""
    fields = iter(name_status.split("\0"))
    found: list[Removal] = []
    for status in fields:
        if not status:
            continue
        old = next(fields)
        found.append(Removal(old, next(fields) if status.startswith("R") else None))
    return found


def _bounded(text: str) -> re.Pattern[str]:
    return re.compile(rf"(?<![\w/.-]){re.escape(text)}(?![\w/-]|\.\w)")


def names(page: str, text: str, path: str, unique_name: bool) -> bool:
    """Whether ``text`` (the body of ``page``) names ``path``."""
    if _bounded(path).search(text):
        return True
    folder = posixpath.dirname(page)
    for link in _LINK.findall(text):
        target = link.split("#", 1)[0]
        if (
            target
            and "://" not in target
            and posixpath.normpath(posixpath.join(folder, target)) == path
        ):
            return True
    return unique_name and bool(_bounded(posixpath.basename(path)).search(text))


def _read_at(root: Path, commit: str, paths: list[str]) -> dict[str, str]:
    """The text of each of ``paths`` at ``commit``, in one ``git cat-file --batch`` call."""
    request = "".join(f"{commit}:{path}\n" for path in paths).encode("utf-8")
    result = subprocess.run(
        ["git", "-C", str(root), "cat-file", "--batch"],
        input=request,
        capture_output=True,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(f"git cat-file --batch failed: {result.stderr.decode().strip()}")
    out, texts, at = result.stdout, {}, 0
    for path in paths:
        end = out.index(b"\n", at)
        header = out[at:end].split()
        if len(header) != 3:
            raise RuntimeError(f"git cat-file --batch could not read {commit}:{path}")
        size = int(header[2])
        texts[path] = out[end + 1 : end + 1 + size].decode("utf-8", errors="replace")
        at = end + 1 + size + 1
    return texts


def problems(root: Path, base: str | None = None) -> list[str]:
    """One line per context page this change must update. Raises ``LookupError`` with no base."""
    context = gate_components.comparison_context(root, base)
    merge_base = context["merge_base"]
    if merge_base is None:
        raise LookupError(
            f"no comparison base: {context['reference']} ({context['reference_source']}) "
            "does not resolve to a commit with a merge base with HEAD"
        )
    status = gate._git(root, "diff", "-M", "--name-status", "-z", "--diff-filter=DR", merge_base)
    gone = removals(status)
    if not gone:
        return []
    changed = set(
        gate._git(root, "diff", "--name-only", "--no-renames", "-z", merge_base).split("\0")
    )
    at_base = [
        p
        for p in gate._git(root, "ls-tree", "-r", "-z", "--name-only", merge_base).split("\0")
        if p
    ]
    counts = Counter(posixpath.basename(p) for p in at_base)
    in_scope = _scope()
    pages = sorted(p for p in at_base if in_scope(p) and p not in changed)
    texts = _read_at(root, merge_base, pages)
    lines: list[str] = []
    for removal in gone:
        unique = counts[posixpath.basename(removal.old)] == 1
        for page in pages:
            if names(page, texts[page], removal.old, unique):
                lines.append(
                    f"{page} names {removal.old}, which this change {removal.verb()}: "
                    f"update {page} in this change"
                )
    return lines


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0] if __doc__ else None)
    parser.add_argument("--base", default=None, help="comparison base (default origin/main)")
    args = parser.parse_args(argv)
    root = gate.repo_root()
    try:
        lines = problems(root, args.base)
    except LookupError as exc:
        print(f"[context-coupling] {exc}")
        return 2
    except RuntimeError as exc:
        print(f"[context-coupling] git failed: {exc}")
        return 2
    for line in lines:
        print(line)
    return 1 if lines else 0


if __name__ == "__main__":
    raise SystemExit(main())
