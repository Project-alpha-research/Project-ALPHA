"""``fs.py pack``: the routing a build reads for some paths, inside a byte budget.

For each path, the nearest ``CONTEXT.md`` up the tree (an alpha-cli folder note, then its
workspace file); ``tests/`` and ``docs/`` paths count only when every path is under that folder;
the root file when nothing else is chosen. Then the section of every ``always`` Read first row of
those files. ``CLAUDE.md`` is never printed: the build line already gives it.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

ROUTING_MAX_BYTES = 12_288
TOTAL_MAX_BYTES = 20_480
CONTEXT = "CONTEXT.md"
IDENTITY = "CLAUDE.md"
NONE_MARK = "—"
OWN_FOLDERS = ("tests", "docs")  # their CONTEXT.md is read only when every path is inside
_FENCE = re.compile(r"^\s{0,3}(`{3,}|~{3,})")
_HEADING = re.compile(r"^\s{0,3}(#{1,6})\s+(.*?)\s*#*\s*$")
_LINK = re.compile(r"^\[[^\]]+\]\(([^)\s]+)\)$")


@dataclass(frozen=True)
class Row:
    """One Read first row: the linked file (repo-relative; None when unlinked), Section, When."""

    read: str
    target: str | None
    section: str
    when: str


@dataclass(frozen=True)
class Source:
    path: str
    slug: str | None  # None: the whole file
    text: str

    @property
    def size(self) -> int:
        return len(self.text.encode("utf-8"))

    def render(self) -> str:
        name = self.path if self.slug is None else f"{self.path}#{self.slug}"
        body = self.text if self.text.endswith("\n") or not self.text else self.text + "\n"
        return f"=== {name} {self.size}\n{body}"


@dataclass(frozen=True)
class Pack:
    contexts: tuple[Source, ...]
    sections: tuple[Source, ...]
    not_loaded: tuple[str, ...]

    @property
    def routing(self) -> int:
        return sum(source.size for source in self.contexts)

    @property
    def total(self) -> int:
        return self.routing + sum(source.size for source in self.sections)

    def render(self) -> str:
        sources = (*self.contexts, *self.sections)
        files = len({source.path for source in sources})
        out = [f"pack: {files} files, {self.routing} routing bytes, {self.total} total bytes\n"]
        out += [source.render() for source in sources]
        out += ["=== not loaded\n", *(f"{line}\n" for line in self.not_loaded)]
        return "".join(out)

    def over_budget(self) -> str | None:
        """The one stderr line when a budget is passed, else None."""
        over = []
        if self.routing > ROUTING_MAX_BYTES:
            over.append(f"routing {self.routing} of {ROUTING_MAX_BYTES}")
        if self.total > TOTAL_MAX_BYTES:
            over.append(f"total {self.total} of {TOTAL_MAX_BYTES}")
        return f"over budget: {'; '.join(over)}" if over else None


def github_slug(heading: str) -> str:
    """The anchor GitHub gives a heading (as ``tests/unit/test_docs_links.py`` checks links)."""
    text = re.sub(r"<[^>]+>", "", heading)
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = text.replace("`", "").lower()
    kept = [c for c in text if c in " -_" or unicodedata.category(c)[0] in "LNM"]
    return "".join(kept).replace(" ", "-")


def headings(text: str) -> list[tuple[int, int, str]]:
    """(line index, level, title) for every Markdown heading outside code fences."""
    found, fence = [], None
    for index, line in enumerate(text.splitlines()):
        match = _FENCE.match(line)
        if match:
            marker = match.group(1)
            if fence is None:
                fence = marker
            elif marker[0] == fence[0] and len(marker) >= len(fence):
                fence = None
            continue
        heading = _HEADING.match(line) if fence is None else None
        if heading:
            found.append((index, len(heading.group(1)), heading.group(2)))
    return found


def _read(path: Path) -> str:
    return path.read_bytes().decode("utf-8")  # exactly as stored: no newline translation


def section_text(path: Path, section: str) -> str | None:
    """From the named heading to the next heading of the same or higher level; None if absent."""
    text = _read(path)
    lines = text.splitlines(keepends=True)
    found = headings(text)
    wanted = github_slug(section)
    for position, (index, level, title) in enumerate(found):
        if github_slug(title) == wanted:
            end = next((i for i, lvl, _ in found[position + 1 :] if lvl <= level), len(lines))
            return "".join(lines[index:end])
    return None


def _cells(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def read_first_rows(root: Path, rel: str) -> list[Row]:
    """Rows of the table under ``## Read first`` (columns Read | Section | When)."""
    text = _read(root / rel)
    lines = text.splitlines()
    found = headings(text)
    start = next((i for i, level, t in found if level == 2 and t == "Read first"), None)
    if start is None:
        raise ValueError(f"{rel}: no '## Read first' section")
    end = next((i for i, level, _ in found if i > start and level <= 2), len(lines))
    table = [line for line in lines[start + 1 : end] if line.strip().startswith("|")]
    if not table or _cells(table[0]) != ["Read", "Section", "When"]:
        raise ValueError(f"{rel}: '## Read first' needs a table with columns Read | Section | When")
    rows = []
    for line in table[2:]:
        cells = _cells(line)
        if len(cells) != 3:
            raise ValueError(f"{rel}: Read first row needs exactly 3 cells: {line!r}")
        link = _LINK.match(cells[0])
        target = None
        if link:
            full = (root / rel).parent.joinpath(link.group(1)).resolve()
            target = full.relative_to(root.resolve()).as_posix()
        rows.append(Row(cells[0], target, cells[1], cells[2]))
    return rows


def _repo_path(root: Path, name: str) -> str:
    path = Path(name)
    try:
        rel = (path if path.is_absolute() else root / path).resolve().relative_to(root.resolve())
    except ValueError:
        raise ValueError(f"{name}: outside the repository") from None
    return rel.as_posix()


def _is_folder_note(rel: str) -> bool:
    parts = PurePosixPath(rel).parts  # apps/<app>/src/<package>/<folder>/CONTEXT.md
    return len(parts) == 6 and parts[0] == "apps" and parts[2] == "src"


def _nearest(root: Path, rel: str) -> list[str]:
    """The nearest CONTEXT.md up the tree; a folder note brings its workspace file after it."""
    start = PurePosixPath(rel)
    first = start if (root / rel).is_dir() else start.parent
    found = [
        (folder / CONTEXT).as_posix()
        for folder in (first, *first.parents)
        if (root / folder / CONTEXT).is_file()
    ]
    return found[:2] if found and _is_folder_note(found[0]) else found[:1]


def context_paths(root: Path, paths: list[str]) -> list[str]:
    """The CONTEXT files to read, in path order; root CONTEXT.md when none is chosen."""
    chosen: list[str] = []
    for rel in paths:
        top = PurePosixPath(rel).parts[:1]
        inside = all(PurePosixPath(p).parts[:1] == top for p in paths)
        if top and top[0] in OWN_FOLDERS and not inside:
            continue
        chosen += [c for c in _nearest(root, rel) if c not in chosen]
    return chosen or [CONTEXT]


def pack(root: Path, names: list[str]) -> Pack:
    """The pack for ``names``; ValueError for a usage error (no path, outside, missing row)."""
    if not names:
        raise ValueError("name at least one path")
    paths = [_repo_path(root, name) for name in names]
    chosen = [c for c in context_paths(root, paths) if c != IDENTITY]
    contexts = tuple(Source(rel, None, _read(root / rel)) for rel in chosen)
    loaded: set[tuple[str, str | None]] = {(rel, None) for rel in chosen}
    sections: list[Source] = []
    later: dict[str, tuple[str, str | None]] = {}  # not-loaded line -> its source key
    for rel in chosen:
        for row in read_first_rows(root, rel):
            if row.target is None or row.target == IDENTITY:
                continue
            path = root / row.target
            if not path.is_file():
                raise ValueError(f"{rel}: the row for {row.read} names a missing file")
            whole = row.section == NONE_MARK
            text = _read(path) if whole else section_text(path, row.section)
            if text is None:
                raise ValueError(f"{rel}: {row.target} has no heading {row.section!r}")
            key = (row.target, None if whole else github_slug(row.section))
            if row.when != "always":
                later.setdefault(f"{row.target} | {row.section} | {row.when}", key)
            elif key not in loaded:
                loaded.add(key)
                sections.append(Source(row.target, key[1], text))
    not_loaded = tuple(line for line, key in later.items() if key not in loaded)
    return Pack(contexts, tuple(sections), not_loaded)
