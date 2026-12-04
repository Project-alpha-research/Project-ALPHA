"""Open a stored run by its id: find it, check its file fingerprints, read it once, answer.

The rules: docs/reference/invariants/cli-rule-readings.md, "Opening a stored run".
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from functools import cache, cached_property
from pathlib import Path
from typing import Any

from alpha_cli.artifact_contract import verify_manifest_artifacts
from alpha_cli.run_store import RUN_DIRS, read_manifest, valid_run_id
from alpha_cli.spine import reserve
from alpha_cli.spine.compare import resolve_run
from alpha_cli.spine.errors import SpineError
from alpha_cli.spine.facts import (
    changed_study_file,
    facts_from,
    is_tool_metric,
    read_json,
    require_metric,
    study_summary,
    tool_fact,
)
from alpha_cli.spine.ledger import read_trials_readonly
from alpha_cli.spine.reading import old_grade_text, reading_word, stored_reading
from alpha_cli.spine.report_plain import run_symbol
from alpha_cli.spine.tries import reading_count_sentence
from alpha_core import DataError

CHECKED = "checked"
OLDER_RUN = "older run: no file fingerprints"
FIND_UNCHECKED = "setup find: no file fingerprints"
FILES_CHANGED = "stored files changed"
UNREADABLE = "stored run unreadable"

_CITABLE = (*RUN_DIRS, "setup-studies", "setup-trades")
_FOLDERS = (*_CITABLE, "setups")
_STUDY_SCHEMAS = {"setup-studies": "AlphaSetupStudyV1", "setup-trades": "AlphaSetupTradeV1"}


@dataclass(frozen=True)
class StoredRun:
    """One stored run as it was read; ``summary`` is set for a setup study, trade or find."""

    run_id: str
    folder: Path
    manifest: Mapping[str, Any]
    diagnostics: Mapping[str, Any] | None
    summary: Mapping[str, Any] | None
    file_check: str
    ledger_rows: Callable[[], list[dict[str, Any]]]

    @cached_property
    def reading(self) -> dict[str, Any] | None:
        if self.summary is not None:
            return None
        return stored_reading(self.manifest, self.diagnostics)

    @cached_property
    def symbol(self) -> str | None:
        return run_symbol(self.manifest)

    @cached_property
    def try_count(self) -> Mapping[str, Any] | None:
        """The try-count record stored with the run."""
        trials = (self.diagnostics or {}).get("trials")
        family = trials.get("family") if isinstance(trials, Mapping) else None
        return family if isinstance(family, Mapping) else None

    @cached_property
    def count_sentence(self) -> str | None:
        """The paragraph about the stored counts; None without a reading, counts and symbol."""
        if self.try_count is None or self.symbol is None or self.reading is None:
            return None
        return reading_count_sentence(dict(self.try_count), self.symbol)

    @cached_property
    def labels(self) -> list[str]:
        """The stored labels, as read now, plus "repeat" from the ledger."""
        labels = reserve.read_labels(self.manifest)
        # A run is a repeat when its first ledger row says so (the same test after a code change
        # has a new run folder); the label lives in the ledger row only, never in the manifest.
        first = next(
            (
                row
                for row in self.ledger_rows()
                if row.get("run_id") == self.run_id and row.get("kind", "rule_test") == "rule_test"
            ),
            None,
        )
        if first is not None and "repeat" in (first.get("labels") or ()) and "repeat" not in labels:
            labels.append("repeat")
        return labels

    @cached_property
    def facts(self) -> list[dict[str, Any]]:
        if self.summary is not None:
            return list(self.summary.get("facts", []))
        return facts_from(self.run_id, self.manifest, self.diagnostics or {})

    @cached_property
    def flags(self) -> list[dict[str, Any]]:
        return list((self.diagnostics or {}).get("flags", []))

    @cached_property
    def audit(self) -> list[dict[str, Any]]:
        return list((self.diagnostics or {}).get("audit", []))


@dataclass(frozen=True)
class ListedRun:
    """One list row's stored run: the run, or the word for why it cannot be shown."""

    run: StoredRun | None = None
    problem: str | None = None
    reading: dict[str, Any] | None = None

    def word(self, evidence: str | None, letter: object) -> str:
        """The row's word: the problem, the ledger's own word, the run's, or the old grade."""
        if self.problem:
            return self.problem
        if evidence:
            return evidence
        if self.reading:
            return reading_word(self.reading)
        return old_grade_text(str(letter) if letter else None)


def _changed(run_id: str, detail: str) -> SpineError:
    return SpineError(
        "STORED_FILES_CHANGED",
        f"Stored files changed in run {run_id}: {detail}. No reading is shown.",
        "Do not use this run. Restore its folder from a backup (alpha home restore).",
    )


def _unreadable(message: str) -> SpineError:
    return SpineError(
        "INVALID_ARTIFACT",
        message,
        "Run alpha test again from the saved spec after correcting the artifact error.",
    )


def _check_study(run_id: str, folder: Path, manifest: Mapping[str, Any]) -> None:
    try:
        name = changed_study_file(folder, manifest)
    except FileNotFoundError as exc:
        name = Path(exc.filename).name
    if name is not None:
        raise _changed(run_id, f"artifact {name} hash or size mismatch")


def _read(run_id: str, folder: Path, ledger_rows: Callable[[], list[dict[str, Any]]]) -> StoredRun:
    """Check the fingerprints first, then read and parse the run's documents."""
    manifest = read_manifest(folder)
    kind = folder.parent.name
    schema = manifest.get("schema")
    study = kind in _STUDY_SCHEMAS and schema == _STUDY_SCHEMAS[kind]
    find = kind == "setups"
    version = manifest.get("schema_version")
    if find:
        if schema != "AlphaSetupFindV1":
            raise ValueError("invalid setup find manifest")
        file_check = FIND_UNCHECKED
    elif study:
        _check_study(run_id, folder, manifest)
        file_check = CHECKED
    elif version == 3:
        try:
            verify_manifest_artifacts(folder, manifest)
        except DataError as exc:
            raise _changed(run_id, str(exc).replace(f" at {folder}", "")) from exc
        file_check = CHECKED
    elif version in (None, 1, 2):
        file_check = OLDER_RUN
    else:
        raise _unreadable(
            f"Run {run_id}: manifest schema_version {version} is not one this ALPHA reads."
        )
    path = folder / "diagnostics.json"
    diagnostics = read_json(path) if path.exists() else None
    summary = None
    if study:
        summary = study_summary(folder, manifest)
    elif find:
        summary = read_json(folder / "summary.json")
        if summary.get("find_id") != run_id or manifest.get("find_id") != run_id:
            raise ValueError("setup find summary or manifest identity mismatch")
    return StoredRun(run_id, folder, manifest, diagnostics, summary, file_check, ledger_rows)


def _folder(home: Path, run_id: str) -> Path:
    if valid_run_id(run_id):
        for directory in _FOLDERS:
            folder = home / directory / run_id
            if (folder / "manifest.json").is_file():
                return folder
    raise SpineError(
        "UNKNOWN_RUN",
        f"Unknown completed run {run_id!r}.",
        "Run alpha results --json to list recorded runs.",
    )


class StoredRuns:
    """The stored runs one command opens; each is checked once. Never keep it across commands."""

    def __init__(self, home: Path) -> None:
        self._home = home
        self._opened: dict[str, StoredRun | SpineError] = {}
        # Read on first use of a run's labels, then kept for this command.
        self._ledger_rows = cache(lambda: read_trials_readonly(home))

    @cached_property
    def _citable(self) -> set[str]:
        """The ids a citation may name; a setup find is not one."""
        return {
            manifest.parent.name
            for directory in _CITABLE
            for manifest in (self._home / directory).glob("*/manifest.json")
            if valid_run_id(manifest.parent.name)
        }

    def open(self, run_id: str, *, prefix: bool = False) -> StoredRun:
        """The run with this id, or with ``prefix`` the one citable run it starts.

        Every failure is a ``SpineError``."""
        if prefix:
            run_id = resolve_run(run_id, self._citable)
        found = self._opened.get(run_id)
        if found is None:
            try:
                found = _read(run_id, _folder(self._home, run_id), self._ledger_rows)
            except SpineError as exc:
                found = exc
            except (ValueError, OSError, DataError, KeyError, TypeError) as exc:
                found = _unreadable(str(exc))
            self._opened[run_id] = found
        if isinstance(found, SpineError):
            raise found
        return found

    def fact(self, ref: str, citation: str) -> dict[str, Any]:
        """One stored fact of a cited run; ``citation`` is ``metric`` or ``metric@output_id``."""
        metric, _, output_id = citation.partition("@")
        require_metric(metric)
        run = self.open(ref, prefix=True)
        if is_tool_metric(metric):
            fact = tool_fact(self._home, run.run_id, metric, output_id or None)
            labels = run.manifest.get("spine", {}).get("labels", [])
            health = [label for label in labels if label.startswith("data-health-")]
            return {**fact, "labels": list(dict.fromkeys([*fact.get("labels", []), *health]))}
        if output_id:
            raise SpineError(
                "INVALID_CITATION", "Only tool facts take an output id.", "Run alpha results cite."
            )
        stored = {fact["metric"]: fact for fact in run.facts}
        if metric not in stored:
            raise SpineError(
                "METRIC_NOT_STORED",
                f"Run {run.run_id} has no stored fact {metric} in its run folder.",
                "Cite tool facts with alpha results cite <run_id> <metric> --tool-output <id>.",
            )
        return stored[metric]

    def flags(self, ref: str) -> list[dict[str, str]]:
        """The stored diagnostic flags of a cited run; none without diagnostics."""
        return self.open(ref, prefix=True).flags

    def listed(self, run_id: object) -> ListedRun:
        """The run of one list row; one run's fault becomes its problem word, never an error."""
        if not run_id:
            return ListedRun()
        run = None
        try:
            run = self.open(str(run_id))
            return ListedRun(run, None, run.reading)
        except SpineError as exc:
            code = exc.payload["code"]
            if code == "UNKNOWN_RUN":
                return ListedRun()
            return ListedRun(
                problem=FILES_CHANGED if code == "STORED_FILES_CHANGED" else UNREADABLE
            )
        except (ValueError, OSError, DataError, KeyError, TypeError):
            return ListedRun(run, UNREADABLE)  # opened, but its numbers give no reading
