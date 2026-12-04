"""Recheck a stored rule test: compute it again with the current code and compare.

A recheck is not a trial and not a new observation. It runs the same `prepare_asset` and
`write_run` as a normal test, into a scratch folder that is removed afterwards, with the ledger
as it was when the stored run was computed. It writes no ledger row, no run folder and no
manifest, and it changes no stored file. With nothing stored to compare with, it computes
nothing and says so.
"""

from __future__ import annotations

import contextlib
import dataclasses
import io
import tempfile
import time
from collections.abc import Callable, Mapping
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Any

from alpha_cli import _artifacts, _gauntlet
from alpha_cli.spine import idea_card
from alpha_cli.spine.deflation import spine_test_key
from alpha_cli.spine.errors import SpineError
from alpha_cli.spine.ledger import read_trials_readonly
from alpha_cli.spine.reading_read import StoredRuns
from alpha_cli.spine.recheck_compare import MISMATCH_EXIT, compare_runs
from alpha_cli.spine.run import gauntlet_knobs, new_result, prepare_asset, write_run
from alpha_cli.spine.spec import Costs, IdeaSpec
from alpha_cli.spine.trial_reader import spine_snapshot
from alpha_cli.spine.trial_record import TestKey, row_test_key

__all__ = ["MISMATCH_EXIT", "NOTHING", "recheck_idea", "recheck_one"]

NOTHING = "no stored result to compare with"
DATA_CHANGED = (
    "no stored result for this data: the stored bars changed since the last stored run of this "
    "test, so there is nothing to compare with"
)
OTHER_SETTINGS = (
    "no stored result with the same settings: the stored runs of this test used other engine "
    "settings (--quick, --seed or no diagnostics), so there is nothing to compare with"
)
OLDER_RULE = (
    "The stored run used the older identity rule: it fingerprinted the whole stored bar file, "
    "held-back rows included. Its numbers are compared with the numbers computed now from the "
    "rows before the boundary; its identity is not compared."
)
FLAT_COSTS = (
    "This idea file states no costs. The stored run is older than the asset-class default, so it "
    "is rechecked with the flat costs it was made with (fee 1, slippage 2 basis points)."
)
SHOWN = 10
ENGINE_LABELS = ("quick", "no-diagnostics")
# Not settings of the result: the worker count; `tier2_mode` is not recorded in the manifest.
NOT_SETTINGS = ("max_workers", "tier2_mode")
# The reader's codes for one stored run's fault: that asset's error, not the command's.
RUN_FAULTS = ("STORED_FILES_CHANGED", "INVALID_ARTIFACT")


def _settings(knobs: _gauntlet.GauntletParams, labels: list[str]) -> dict[str, Any]:
    """The engine settings a stored run must share: the gauntlet knobs and the engine labels."""
    found = {f.name: getattr(knobs, f.name) for f in dataclasses.fields(knobs)}
    for name in NOT_SETTINGS:
        found.pop(name, None)
    found["labels"] = sorted(set(ENGINE_LABELS) & set(labels))
    return found


def _stored_settings(manifest: Mapping[str, Any], wanted: dict[str, Any]) -> dict[str, Any]:
    metadata = manifest.get("metadata") or {}
    found = {name: metadata.get(name) for name in wanted if name != "labels"}
    labels = (manifest.get("spine") or {}).get("labels") or []
    return {**found, "labels": sorted(set(ENGINE_LABELS) & set(labels))}


def _stored_run(
    runs: StoredRuns,
    rows: list[dict[str, Any]],
    key: TestKey | None,
    wanted: dict[str, Any],
    same_asset: tuple[str, str, str | None],
) -> tuple[str, int] | str:
    """The newest non-error stored run of this test key with the same engine settings, and the
    index of the ledger row that first recorded that run (the ledger it was computed with is
    every row before it). Otherwise the reason there is nothing to compare with."""
    same_key = False
    for row in reversed(rows):
        run_id = row.get("run_id")
        if (
            key is None
            or row_test_key(row) != key
            or "error" in (row.get("labels") or ())
            or not isinstance(run_id, str)
        ):
            continue
        try:
            manifest = runs.open(run_id).manifest
        except SpineError as exc:
            if exc.payload["code"] != "UNKNOWN_RUN":
                raise
            continue
        same_key = True
        if _stored_settings(manifest, wanted) != wanted:
            continue
        first = next(
            r for r in rows if r.get("run_id") == run_id and "error" not in (r.get("labels") or ())
        )
        return run_id, int(first["trial_index"])
    if same_key:
        return OTHER_SETTINGS
    if any(
        row_test_key(row) is not None
        and (row.get("spec_sha256"), row.get("symbol"), row.get("store")) == same_asset
        and "error" not in (row.get("labels") or ())
        for row in rows
    ):
        return DATA_CHANGED
    return NOTHING


def _earlier_ledger(home: Path, scratch: Path, upto: int) -> None:
    """Copy the ledger rows before row `upto` into the scratch folder (the home is only read)."""
    lines = (home / "ledger" / "trials.jsonl").read_bytes().splitlines(keepends=True)
    target = scratch / "ledger" / "trials.jsonl"
    target.parent.mkdir(parents=True)
    target.write_bytes(b"".join(lines[: upto - 1]))


def frozen_costs(
    idea: IdeaSpec, prepared: Any, manifest: Mapping[str, Any], result: dict[str, Any]
) -> Any:
    """A class-default run is rechecked (and confirmed) with the costs it stored, never with
    today's table."""
    if not idea.costs_class_default:
        return prepared
    spine = manifest.get("spine")
    used = spine.get("costs") if isinstance(spine, dict) else None
    if not isinstance(used, dict):
        raise ValueError(f"stored run {manifest.get('run_id')} takes class costs but stored none")
    result["costs"] = used
    spec = replace(prepared.spec, fee_bps=used["fee_bps"], slippage_bps=used["slippage_bps"])
    return replace(prepared, spec=spec)


def _compute(
    idea: IdeaSpec,
    prepared: Any,
    home: Path,
    knobs: _gauntlet.GauntletParams,
    result: dict[str, Any],
    stored: tuple[str, int],
    runs: StoredRuns,
) -> dict[str, Any]:
    run_id, index = stored
    run = runs.open(run_id)
    current = prepared.identity.execution_fingerprint
    prepared = frozen_costs(idea, prepared, run.manifest, result)
    # The stored run id seeds the price-noise copies: the same seed, so the same test again,
    # even when the code (and so a new run id) changed.
    prepared = replace(prepared, identity=replace(prepared.identity, run_id=run_id))
    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="alpha-recheck-") as name:
        scratch = Path(name)
        _earlier_ledger(home, scratch, index)
        result["run_dir"] = str(_artifacts.run_dir(scratch, run_id))
        # The report library names the scratch folder, which is gone afterwards: keep it quiet.
        with contextlib.redirect_stdout(io.StringIO()):
            write_run(
                idea,
                prepared,
                home,
                scratch,
                knobs,
                "recheck",
                result,
                snapshot=spine_snapshot(scratch),
                figures=False,
            )
        compared = compare_runs(run.folder, Path(result["run_dir"]))
    then = run.manifest.get("execution_fingerprint")
    return {
        "compared_with": run_id,
        "computed": True,
        "seconds": round(time.monotonic() - started, 2),
        "match": not compared.differences,
        "bit_identical": compared.bit_identical,
        "differences": compared.differences[:SHOWN],
        "differences_total": len(compared.differences),
        "code_changed": then != current,
        "identity_note": OLDER_RULE if _older_rule(run.manifest) else None,
    }


def _older_rule(manifest: Mapping[str, Any]) -> bool:
    """A run stored before the fix names a whole-file fingerprint in its health record."""
    health = manifest.get("data_health")
    series = health.get("series") if isinstance(health, dict) else None
    return isinstance(series, list) and any(
        isinstance(row, dict) and "source_fingerprint" in row for row in series
    )


def _nothing(why: str) -> dict[str, Any]:
    return {"compared_with": None, "computed": False, "match": None, "reason": why}


def _recheck_asset(
    idea: IdeaSpec,
    asset: str,
    home: Path,
    knobs: _gauntlet.GauntletParams,
    rows: list[dict[str, Any]],
    runs: StoredRuns,
    result: dict[str, Any],
    accept_bad_data: str | None = None,
    report_time: datetime | None = None,
) -> None:
    """Fill ``result`` (from `new_result`) with the recheck of one asset."""
    prepared = prepare_asset(
        idea,
        asset,
        home,
        knobs,
        result,
        accept_bad_data=accept_bad_data,
        report_time=report_time,
    )
    key = spine_test_key(
        idea.spec_sha256,
        result["symbol"],
        result["first_ts"],
        result["last_ts"],
        result["periods_per_year"],
        store=result["store"],
        data_id=result["idea_id"],
    )
    stored = _stored_run(
        runs,
        rows,
        key,
        _settings(knobs, result["labels"]),
        (idea.spec_sha256, result["symbol"], result["store"]),
    )
    result["recheck"] = (
        _nothing(stored)
        if isinstance(stored, str)
        else _compute(idea, prepared, home, knobs, result, stored, runs)
    )


def recheck_one(
    idea: IdeaSpec,
    asset: str,
    *,
    home: Path,
    knobs: _gauntlet.GauntletParams,
    quick: bool,
    no_diagnose: bool,
) -> dict[str, Any]:
    """The recheck of one asset with the given engine settings; raises on any failure."""
    result = new_result(asset, quick=quick, no_diagnose=no_diagnose)
    _recheck_asset(idea, asset, home, knobs, read_trials_readonly(home), StoredRuns(home), result)
    return result


def _flat_cost_spec(idea: IdeaSpec) -> IdeaSpec | None:
    """The same spec with the flat default costs, when the spec states no costs; else None."""
    if "costs" in idea.model_fields_set:
        return None
    return idea.model_copy(update={"costs": Costs()})


def recheck_idea(
    idea: IdeaSpec,
    *,
    home: Path,
    seed: int = 7,
    quick: bool = False,
    no_diagnose: bool = False,
    accept_bad_data: str | None = None,
    report_time: datetime | None = None,
    stage: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """One recheck per asset, in the shape of a rule-test result with a `recheck` block.

    ``stage`` is told "testing X (n of N)" as each asset starts, for the progress line."""
    idea_card.require(home, idea.idea_card)
    knobs = gauntlet_knobs(seed, quick)
    rows = read_trials_readonly(home)
    runs = StoredRuns(home)
    results = []
    for number, asset in enumerate(idea.assets, start=1):
        if stage is not None:
            stage(f"testing {asset} ({number} of {len(idea.assets)})")
        result = new_result(asset, quick=quick, no_diagnose=no_diagnose)
        try:
            _recheck_asset(
                idea, asset, home, knobs, rows, runs, result, accept_bad_data, report_time
            )
            older = _flat_cost_spec(idea)
            if older is not None and not result["recheck"]["computed"]:
                # A spec without costs meant the flat default before 2026-11-22; a run stored
                # then is found under that spec and rechecked with the costs it stored.
                earlier = new_result(asset, quick=quick, no_diagnose=no_diagnose)
                _recheck_asset(
                    older, asset, home, knobs, rows, runs, earlier, accept_bad_data, report_time
                )
                if earlier["recheck"]["computed"]:
                    note = earlier["recheck"]["identity_note"]
                    earlier["recheck"]["identity_note"] = (
                        f"{note} {FLAT_COSTS}" if note else FLAT_COSTS
                    )
                    result = earlier
        except Exception as exc:  # one asset's failure is reported; the others continue
            if isinstance(exc, SpineError) and exc.payload["code"] not in RUN_FAULTS:
                raise
            result["error"] = f"{type(exc).__name__}: {exc}"
            result["recheck"] = _nothing(result["error"])
        found = result["recheck"]
        results.append(
            {
                "asset": asset,
                "symbol": result["symbol"],
                "store": result["store"],
                "run_id": found.get("compared_with"),
                "executed": found["computed"],
                "labels": result["labels"],
                "error": result["error"],
                "recheck": found,
            }
        )
    return {
        "recheck": True,
        "spec_sha256": idea.spec_sha256,
        "name": idea.name,
        "trials_total": len(rows),
        "results": results,
    }
