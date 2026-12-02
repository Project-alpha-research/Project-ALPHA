"""Context pages name only files, commands and tests that exist.

Scope: ``CLAUDE.md``, ``AGENTS.md``, every ``CONTEXT.md``, ``docs/reference/**/*.md`` (not the
dated logs ``owner-decisions*.md`` and ``file-system-measurement.md``), ``.claude/agents/*.md``,
``.claude/rules/*.md``, ``.claude/skills/*/SKILL.md``, ``docs/roadmap/refactors/*.md`` and the
READMEs of ``apps/*`` and ``packages/*``. Fenced code blocks are skipped, as in
``test_docs_links``.

Each inline code span is checked. A span with no space:

(a) with a ``/`` that ends in a source or document suffix, or that starts with a top folder, must be
    a tracked file or folder (from the repo root, from the page's folder, or as a path suffix);
(b) with no ``/`` that ends in ``.py``, ``.md`` or ``.sh`` must be the name of a tracked file;
(e) of the form ``PATH::NAME`` must name an existing ``PATH`` whose text holds ``NAME``.

Any span:

(c) that starts with ``alpha `` or ``uv run alpha `` must be a registered command and options;
(d) that names ``fs.py X`` or ``gate.py X`` must name a subcommand of that script.

A span that holds ``< > * { } ... $ NNNN YYYY`` is a placeholder and is skipped. A deletion,
split or move that leaves a page naming the old file or command fails here, so the page is fixed in
the same pull request.
"""

from __future__ import annotations

import argparse
import itertools
import posixpath
import re
import subprocess
from functools import cache
from pathlib import Path

import fs
import gate

from tests.unit.test_docs_links import _prose_lines
from tests.unit.test_research_playbook import command_problem

ROOT = Path(__file__).parents[2]

# Paths absent from the tracked tree by design. This tuple may only shrink.
MAY_BE_ABSENT = (
    "tests/holdout/",  # guarded: hidden tests are not in the tree
    ".venv",
    "workers/afml/.venv",
    "workers/qlib/.venv",
    "workers/rdagent/.venv",
    "workers/literature/.venv",
    "apps/alpha-web/src/alpha_web/static/app/",  # built by the frontend build
)
MAY_BE_ABSENT_MAX = 7

TOP_FOLDERS = (
    "apps/",
    "packages/",
    "workers/",
    "scripts/",
    "tests/",
    "docs/",
    "research/",
    ".claude/",
    ".agents/",
    ".github/",
)
PATH_SUFFIXES = (".py", ".ts", ".tsx", ".sh", ".md", ".toml", ".yml", ".yaml")
NAME_SUFFIXES = (".py", ".md", ".sh")
DATED_LOGS = ("file-system-measurement.md",)
FIX = "Name the new path, or remove the sentence, or move it to the decision log."

_SPAN = re.compile(r"(`+)((?:(?!\1).)+?)\1")
_PLACEHOLDER = re.compile(r"[<>*{}$]|\.\.\.|NNNN|YYYY")
_ALPHA = re.compile(r"^(?:uv run )?alpha ")
_SCRIPT = re.compile(r"^(?:uv run )?(?:python )?(?:scripts/)?(fs|gate)\.py\s+(\S+)")
_LINE_REF = re.compile(r"(?:#[^/]*|:\d+(?:-\d+)?)$")


@cache
def tracked() -> frozenset[str]:
    out = subprocess.run(
        ["git", "-C", str(ROOT), "ls-files", "-z"], check=True, capture_output=True
    ).stdout.decode("utf-8")
    return frozenset(p for p in out.split("\0") if p)


@cache
def tracked_folders() -> frozenset[str]:
    folders: set[str] = set()
    for path in tracked():
        parts = path.split("/")[:-1]
        folders.update("/".join(parts[: i + 1]) for i in range(len(parts)))
    return frozenset(folders)


@cache
def tracked_names() -> frozenset[str]:
    return frozenset(p.rsplit("/", 1)[-1] for p in tracked())


def in_scope(path: str) -> bool:
    parts = path.split("/")
    name = parts[-1]
    if path in ("CLAUDE.md", "AGENTS.md") or name == "CONTEXT.md":
        return True
    if path.startswith("docs/reference/") and name.endswith(".md"):
        return not name.startswith("owner-decisions") and name not in DATED_LOGS
    if posixpath.dirname(path) == "docs/roadmap/refactors":
        return name.endswith(".md")
    if len(parts) == 3 and parts[0] == ".claude" and parts[1] in ("agents", "rules"):
        return name.endswith(".md")
    if len(parts) == 4 and parts[:2] == [".claude", "skills"]:
        return name == "SKILL.md"
    return len(parts) == 3 and parts[0] in ("apps", "packages") and name == "README.md"


def pages() -> list[str]:
    return sorted(p for p in tracked() if in_scope(p))


def _absent_by_design(path: str) -> bool:
    for entry in MAY_BE_ABSENT:
        bare = entry.rstrip("/")
        if path.rstrip("/") == bare or path.startswith(bare + "/"):
            return True
    return False


def resolve(page: str, path: str) -> str | None:
    """The tracked file or folder ``path`` names from ``page``, or None."""
    bare = path.rstrip("/")
    if bare.startswith("./"):
        bare = bare[2:]
    folder = posixpath.dirname(page)
    candidates = [bare, posixpath.normpath(posixpath.join(folder, bare))]
    for candidate in candidates:
        if candidate in tracked() or candidate in tracked_folders():
            return candidate
    if bare.startswith("../") or not bare:
        return None
    tail = "/" + bare
    for known in (*tracked(), *tracked_folders()):
        if known.endswith(tail):
            return known
    return None


def _choices(text: str) -> list[str]:
    """``text`` with each ``a|b|c`` word expanded into one text per choice."""
    words = [w.split("|") if "|" in w and not w.startswith("<") else [w] for w in text.split()]
    return [" ".join(combo) for combo in itertools.product(*words)]


@cache
def subcommands(script: str) -> frozenset[str]:
    parser = {"fs": fs, "gate": gate}[script].build_parser()
    names: set[str] = set()
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            names.update(action.choices)
    return frozenset(names)


def _path_problem(page: str, span: str) -> str | None:
    if "::" in span:
        path, *names = span.split("::")
        if "/" not in path:
            return None
        found = resolve(page, path)
        if found is None or found not in tracked():
            return "names a file that does not exist"
        text = (ROOT / found).read_text(encoding="utf-8")
        for name in names:
            name = name.split("[", 1)[0].rstrip("()")
            if name and name not in text:
                return f"names {name!r}, which {found} does not hold"
        return None
    path = _LINE_REF.sub("", span)
    if "/" in path:
        if not (path.endswith(PATH_SUFFIXES) or path.startswith(TOP_FOLDERS)):
            return None
        if _absent_by_design(path) or resolve(page, path) is not None:
            return None
        return "names a file or folder that does not exist"
    if path.endswith(NAME_SUFFIXES) and path not in NAME_SUFFIXES and path not in tracked_names():
        return "names a file that does not exist"
    return None


def span_problem(page: str, span: str) -> str | None:
    """Why the code span ``span`` on ``page`` names something that does not exist, or None."""
    span = span.strip()
    if _PLACEHOLDER.search(span):
        return None  # an example or a runtime path, not a name to check
    if _ALPHA.match(span):
        for choice in _choices(span):
            why = command_problem(choice)
            if why:
                return why
        return None
    script = _SCRIPT.match(span)
    if script:
        name, word = script.groups()
        if word.startswith("-"):
            return None
        missing = [w for w in word.split("|") if w not in subcommands(name)]
        if missing:
            return f"{name}.py has no command {', '.join(missing)}"
        return None
    if " " in span or "://" in span:
        return None
    return _path_problem(page, span)


def page_problems(page: str) -> list[str]:
    problems: list[str] = []
    text = (ROOT / page).read_text(encoding="utf-8")
    for number, line in _prose_lines(text):
        for match in _SPAN.finditer(line):
            why = span_problem(page, match.group(2))
            if why:
                problems.append(f"{page}:{number}: `{match.group(2).strip()}` {why}")
    return problems


def test_rules_on_examples() -> None:
    page = "docs/reference/invariants/testing.md"
    assert span_problem(page, "scripts/gate.py") is None
    assert span_problem(page, "scripts/no_such_script.py") is not None
    assert span_problem(page, "gate_select.py") is None
    assert span_problem(page, "no_such_name.py") is not None
    assert span_problem(page, "documentation.md") is None  # beside the page
    assert span_problem(page, "tests/holdout/") is None  # absent by design
    assert span_problem(page, "<run_dir>/manifest.json") is None  # placeholder
    assert span_problem(page, "data_dir/ml_timing.json") is None  # runtime file
    assert span_problem(page, ".py") is None  # a suffix only
    assert span_problem(page, "theme.ts") is None  # bare .ts name: not checked
    assert span_problem(page, "scripts/gate.py::matches_quant") is None
    assert span_problem(page, "scripts/gate.py::no_such_function") is not None
    assert span_problem(page, "gate.py check") is None
    assert span_problem(page, "uv run python scripts/gate.py check") is None
    assert span_problem(page, "fs.py orient|search|map") is None
    assert span_problem(page, "fs.py stale|owners") is not None
    assert span_problem(page, "alpha test --help") is None
    assert span_problem(page, "alpha no-such-command") is not None
    assert span_problem(page, "alpha test|no-such-command") is not None
    assert span_problem(page, "alpha ... --json") is None  # placeholder


def test_may_be_absent_only_shrinks() -> None:
    assert len(MAY_BE_ABSENT) <= MAY_BE_ABSENT_MAX
    for entry in MAY_BE_ABSENT:
        bare = entry.rstrip("/")
        assert bare not in tracked() and bare not in tracked_folders(), f"{entry} is tracked now"


def test_context_pages_name_what_exists() -> None:
    scope = pages()
    assert "CLAUDE.md" in scope and "CONTEXT.md" in scope
    assert "docs/roadmap/refactors/README.md" in scope
    assert not any("owner-decisions" in p for p in scope)
    problems = [problem for page in scope for problem in page_problems(page)]
    assert not problems, f"{len(problems)} names that do not exist. {FIX}\n" + "\n".join(problems)
