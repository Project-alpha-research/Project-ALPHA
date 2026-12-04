"""Read recorded rule trials and quote their stored facts."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Annotated, Any, cast

import typer

from alpha_cli._cli_json import emit
from alpha_cli.ml_reading import fold_table
from alpha_cli.results_other_runs import NOT_HELD, folder_rows, forecast_show, ml_fields
from alpha_cli.results_summary import summary_lines, table
from alpha_cli.run_store import RUN_DIRS, valid_run_id
from alpha_cli.spine import book, reserve
from alpha_cli.spine.check import FlagLookup, check_text, render_check
from alpha_cli.spine.compare import (
    DEFAULT_METRICS,
    Lookup,
    compare_runs,
    render_compare,
    resolve_run,
)
from alpha_cli.spine.data_health import health_sentence
from alpha_cli.spine.errors import SpineError, fail, unreadable_file
from alpha_cli.spine.facts import (
    build_facts,
    plain_basis,
    read_json,
    require_metric,
    tool_fact,
    tool_outputs,
)
from alpha_cli.spine.label_meaning import legend_line
from alpha_cli.spine.ledger import read_trials
from alpha_cli.spine.reading import reading_text
from alpha_cli.spine.reading_read import (
    CHECKED,
    ListedRun,
    StoredRun,
    StoredRuns,
)
from alpha_cli.spine.stores import typed_symbol
from alpha_cli.spine.trial_reader import family_counts, spine_snapshot
from alpha_cli.toolbox.registry import METRIC_OUTPUTS
from alpha_core import DataError
from alpha_core.config import AlphaSettings

results_app = typer.Typer(
    help="List rule tests and quote their stored results.", invoke_without_command=True
)


def _error(exc: ValueError | OSError | DataError, json_out: bool) -> None:
    fail(
        exc
        if isinstance(exc, SpineError)
        else SpineError(
            "INVALID_ARTIFACT",
            str(exc),
            "Run alpha test again from the saved spec after correcting the artifact error.",
        ),
        json_out,
    )


_BENCHMARKS = {
    "rule_test": "buy-and-hold, full history",
    "ml_run": "equal-weight basket, scored days",
}


def _when(stamp: object) -> str:
    """``YYYY-MM-DD HH:MM`` from a stored ISO time; anything else is shown as stored."""
    text = str(stamp)
    return f"{text[:10]} {text[11:16]}" if len(text) >= 16 and text[10] in "T " else text


def _row_word(listed: ListedRun, row: dict[str, Any], evidence: str | None) -> str:
    """The run's problem, else the ledger row's own evidence word; an older row is read from its
    run, or by its letter."""
    if str(row.get("kind", "")).startswith("tool:") and not evidence and not listed.problem:
        return "tool reading"
    return listed.word(evidence, row["verdict"])


def _finish_item(item: dict[str, Any], found: Mapping[str, Any], listed: ListedRun) -> None:
    """Give one JSON list item its reading, and a reason for each value it does not hold."""
    reading = found.get("reading") or (None if found.get("from_folder") else listed.reading)
    item["reading"] = None if listed.problem else reading
    item.update(evidence=found.get("evidence"), aim_relation=found.get("aim_relation"))
    why = (
        "an investigation-tool row; see alpha results show for its output"
        if str(item["kind"]).startswith("tool:")
        else NOT_HELD
        if item["trial_index"] is None
        else "unavailable in the stored ledger row"
    )
    item["reasons"] = {
        key: why for key in ("oos_sharpe", "benchmark_sharpe", "flags_count") if item[key] is None
    }
    if listed.problem:
        item["reasons"]["reading"] = listed.problem


@results_app.callback()
def list_results(
    ctx: typer.Context,
    limit: int = typer.Option(20, min=1, help="Maximum rows, newest first."),
    symbol: str | None = None,
    name: str | None = None,
    idea_id: str | None = None,
    tools: bool = typer.Option(False, "--tools", help="Also list single tool readings."),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """List recorded tests and runs; a tool reading belongs to its run (see results show)."""
    if ctx.invoked_subcommand is not None:
        return
    try:
        rows = read_trials(AlphaSettings().data_dir)
        said = None
        if symbol is not None:
            symbol, said = typed_symbol(symbol, data_dir=AlphaSettings().data_dir)
        if not rows:
            raise SpineError(
                "EMPTY_LEDGER",
                "No rule trials are recorded.",
                "Run alpha test with a saved spec or rule flags.",
            )
        home = AlphaSettings().data_dir
        runs = StoredRuns(home)
        # Older ledger rows have no idea id; use their completed manifest if available.
        for row in rows:
            if row.get("run_id") and not row.get("idea_id"):
                run = runs.listed(row["run_id"]).run
                row["idea_id"] = run.manifest.get("idea_id") if run else None
        everything = sorted(
            [
                {**row, **ml_fields(home, runs, row)} if row.get("kind") == "ml_run" else row
                for row in rows
            ]
            + folder_rows(home, runs),
            key=lambda row: str(row["recorded_at"]),
        )
        selected = [
            row
            for row in reversed(everything)
            if (tools or not str(row.get("kind", "")).startswith("tool:"))
            and (symbol is None or row.get("symbol") == symbol)
            and (name is None or row.get("name") == name)
            and (idea_id is None or row.get("idea_id") == idea_id)
        ][:limit]
        items = [
            {
                **{
                    key: row.get(key)
                    for key in (
                        "trial_index",
                        "recorded_at",
                        "kind",
                        "name",
                        "symbol",
                        "verdict",
                        "oos_sharpe",
                        "benchmark_sharpe",
                        "labels",
                        "run_id",
                        "idea_id",
                    )
                },
                "flags_count": len(row["flags"]) if isinstance(row.get("flags"), list) else None,
            }
            for row in selected
        ]
        lines = table(
            (
                "trial",
                "recorded",
                "kind",
                "name",
                "symbol",
                "reading",
                "OOS Sharpe",
                "benchmark Sharpe",
                "benchmark (period)",
                "labels",
                "run",
                "idea",
                "flags (count)",
            ),
            [
                [
                    _row_word(runs.listed(row["run_id"]), row, found.get("evidence"))
                    if key == "verdict"
                    else _when(row[key])
                    if key == "recorded_at"
                    else row[key]
                    for key in row
                ][:8]
                + [_BENCHMARKS.get(str(row["kind"]))]
                + [row[key] for key in list(row)[8:]]
                for row, found in zip(items, selected, strict=True)
            ],
        )
        legend = legend_line(
            label for row in items for label in cast(list[str], row["labels"] or [])
        )
        if legend:
            lines.append(legend)
        for row, found in zip(items, selected, strict=True):
            _finish_item(row, found, runs.listed(row["run_id"]))
        from alpha_cli.spine.trial_reader import spine_snapshot
        from alpha_cli.spine.tries import sentence, tries

        counted = tries(spine_snapshot(AlphaSettings().data_dir), symbol)
        lines.append(" ".join(filter(None, [said, sentence(counted)])))
        emit(
            {"items": items, "total_trials": len(rows), "tries": counted},
            json_out=json_out,
            fallback="\n".join(lines),
        )
    except (ValueError, OSError, DataError) as exc:
        _error(exc, json_out)


def _tool_fields(home: Path, rdir: Path, manifest: dict[str, Any], run_id: str) -> dict[str, Any]:
    """The investigation tools run on a stored run and the charts it can draw."""
    from alpha_cli.figures import available_figures
    from alpha_cli.toolbox import declarations
    from alpha_cli.toolbox.store import history

    # Investigation-tool outputs live outside the immutable run directory.
    stored_tools = tool_outputs(home, run_id)
    return {
        "tool_history": history(home, run_id),
        "tools": [
            {
                **{
                    key: item[key]
                    for key in ("tool", "id", "params", "recorded_at", "file", "labels", "reading")
                },
                "status": declarations.word_of(item["labels"] or []),
            }
            for item in stored_tools
        ],
        "tool_counts": declarations.counts(item["labels"] or [] for item in stored_tools),
        "charts": [
            entry.definition.figure_id
            for entry in available_figures(rdir, manifest)
            if entry.available
        ],
    }


def _show(home: Path, run: StoredRun) -> dict[str, Any]:
    if run.summary is not None:  # a setup study, trade or find shows its stored summary
        return {"run_id": run.run_id, **run.summary}
    run_id, rdir, manifest = run.run_id, run.folder, dict(run.manifest)
    from alpha_cli.ml_reading import is_ml_manifest

    if is_ml_manifest(manifest):
        return _show_ml(home, rdir, manifest, run_id)
    if manifest.get("command") in ("monte_carlo_classical", "monte_carlo_kronos"):
        return _show_monte_carlo(home, rdir, manifest, run_id)
    if manifest.get("command") in ("forecast_run", "forecast_eval"):
        return forecast_show(rdir, manifest, run_id)
    spine = manifest.get("spine", {})
    rule = spine.get("family") or spine.get("rule", {}).get("kind")
    family_id = f"spine:{rule}" if rule else None
    counts = family_counts(spine_snapshot(home))
    current = next(
        (row for row in counts if row["family_id"] == family_id),
        {"reader_trials": 0, "rows": 0, "outcomes": {}},
    )
    at_run = (run.try_count or {}).get("n_trials_used")
    labels = run.labels
    return {
        **({"reserve_sentence": reserve.SEEN_SENTENCE} if reserve.SEEN in labels else {}),
        "family": {
            "family_id": family_id,
            "trials_at_run": at_run,
            "now": {key: current[key] for key in ("reader_trials", "rows", "outcomes")},
            "reason": None if at_run is not None else "recorded before family counts were used",
        },
        "run_id": run_id,
        "reading": run.reading,
        "idea_id": manifest.get("idea_id"),
        "data_health": manifest.get("data_health"),
        "facts": run.facts,
        "labels": labels,
        "flags": run.flags,
        "audit": run.audit,
        "diagnostics_reason": None if run.diagnostics else _no_diagnostics_reason(manifest),
        **_tool_fields(home, rdir, manifest, run_id),
    }


def _count_text(run: StoredRun) -> str:
    """The one count paragraph under a rule test's reading; nothing for a run without counts."""
    return f"\n{run.count_sentence}" if run.count_sentence else ""


def _show_ml(home: Path, rdir: Path, manifest: dict[str, Any], run_id: str) -> dict[str, Any]:
    """A stored model run: its reading in plain words, its numbers and the tools run on it."""
    from alpha_cli.ml_reading import ml_facts, ml_reading

    reading = ml_reading(home, rdir, manifest)
    trails = str(reading["versus_basket"]).endswith("less than holding the basket.")
    return {
        **(
            {"reserve_sentence": reserve.SEEN_SENTENCE}
            if reserve.SEEN in reserve.read_labels(manifest)
            else {}
        ),
        "run_id": run_id,
        "reading": reading,
        "data_health": None,
        "facts": ml_facts(run_id, reading),
        "labels": [manifest["label"]],
        "flags": [reading["versus_basket"]] if trails else [],
        "audit": [],
        "diagnostics_reason": _no_diagnostics_reason(manifest),
        **_tool_fields(home, rdir, manifest, run_id),
    }


def _show_monte_carlo(
    home: Path, rdir: Path, manifest: dict[str, Any], run_id: str
) -> dict[str, Any]:
    """A stored Monte Carlo run: where the real run sits among the simulated paths."""
    from alpha_cli import _mc_reading
    from alpha_cli.figures import available_figures

    return {
        "run_id": run_id,
        "reading": {
            "kind": "monte_carlo",
            "sentence": "\n".join(_mc_reading.stored_lines(rdir, manifest)),
        },
        "data_health": None,
        "facts": [],
        "labels": [],
        "flags": [],
        "audit": [],
        "tool_history": [],
        "tools": [],
        "tool_counts": {},
        "charts": [
            entry.definition.figure_id
            for entry in available_figures(rdir, manifest)
            if entry.available
        ],
    }


def _show_text_fields(row: dict[str, Any]) -> dict[str, Any]:
    """The details printed as text: the reading is a sentence above; the old letter stays out."""
    hidden = {"data_health", "data_health_sentence"}
    if isinstance(row.get("reading"), dict):
        hidden.add("reading")
    shown = {k: v for k, v in row.items() if k not in hidden}
    if isinstance(shown.get("facts"), list):
        shown["facts"] = [f for f in shown["facts"] if f.get("metric") != "verdict"]
    return _plain_audit(shown)


def _not_completed(row: Mapping[str, Any], reason: str) -> dict[str, Any]:
    return {
        "symbol": row.get("symbol"),
        "run_id": row.get("run_id"),
        "trial_index": row.get("trial_index"),
        "reason": reason,
    }


def show_output(
    home: Path,
    opened: Sequence[StoredRun],
    failed: Sequence[dict[str, Any]],
    assets: Mapping[str, Mapping[str, Any]] | None = None,
) -> tuple[dict[str, Any], str]:
    """The JSON output and the plain text of `alpha results show` for opened runs.

    ``assets`` holds the ledger row of each run of a test id: a run whose record cannot be built
    is then listed as not completed and the rest are shown. Without it the error is raised."""
    shown: list[tuple[dict[str, Any], StoredRun]] = []
    failed = list(failed)
    for run in opened:
        try:
            shown.append(({**_show(home, run), "file_check": run.file_check}, run))
        except (ValueError, OSError, DataError) as exc:
            if assets is None:
                raise
            # One unreadable asset must not hide the others; report it by name.
            reason = f"stored run could not be read: {exc}"
            failed.append(_not_completed(assets[run.run_id], reason))
    runs = [record for record, _ in shown]
    for record in runs:
        record["data_health_sentence"] = health_sentence(record.get("data_health"))
    lines = [
        (f"{row['run_id']} — " if len(runs) > 1 else "")
        + ("" if run.file_check == CHECKED else f"{run.file_check}\n")
        + row["data_health_sentence"]
        + (f"\n{reading_text(row['reading'])}" if isinstance(row.get("reading"), dict) else "")
        + _count_text(run)
        + (
            "\n" + "\n".join(fold_table(row["reading"]["folds"]))
            if isinstance(row.get("reading"), dict) and row["reading"].get("kind") == "ml_run"
            else ""
        )
        for row, run in shown
    ]
    for row in runs:
        lines.append("\n".join(summary_lines(_show_text_fields(row))))
    lines += [f"Not completed: {item['symbol']}: {item['reason']}" for item in failed]
    return {"runs": runs, "failed": failed}, "\n".join(lines)


def _open_test(
    home: Path, runs: StoredRuns, test_id: str
) -> tuple[list[StoredRun], list[dict[str, Any]], dict[str, Mapping[str, Any]]]:
    """Open every asset of a test id that completed and report each one that did not."""
    # Rows written before investigation tools existed carry no kind: they are rule tests.
    rows = [
        row
        for row in spine_snapshot(home).raw_rows.values()
        if row.get("test_id") == test_id and row.get("kind", "rule_test") == "rule_test"
    ]
    assets: dict[str, Mapping[str, Any]] = {}
    for row in rows:
        listed = runs.listed(row.get("run_id"))
        if listed.run or listed.problem:  # a run is stored, readable or not
            assets.setdefault(row["run_id"], row)
    failed = [
        _not_completed(row, "this asset's trial did not complete; no run is stored for it")
        for row in rows
        if not row.get("run_id") or row["run_id"] not in assets
    ]
    if not assets and not failed:
        raise SpineError(
            "UNKNOWN_RUN",
            f"Unknown run or test {test_id!r}.",
            "Run alpha results --json to list recorded runs.",
        )
    opened: list[StoredRun] = []
    for run_id, asset in assets.items():
        try:
            opened.append(runs.open(run_id))
        except SpineError as exc:
            changed = exc.payload["code"] == "STORED_FILES_CHANGED"
            reason = "stored files changed" if changed else f"stored run could not be read: {exc}"
            failed.append(_not_completed(asset, reason))
    return opened, failed, assets


@results_app.command("show")
def show_results(run_id: str, json_out: bool = typer.Option(False, "--json")) -> None:
    """Show sourced facts, observations, audit checks, tool outputs and chart names."""
    try:
        home = AlphaSettings().data_dir
        runs = StoredRuns(home)
        failed: list[dict[str, Any]] = []
        assets: dict[str, Mapping[str, Any]] | None = None
        try:
            opened = [runs.open(run_id)]  # one named run: an unreadable artifact fails loud
        except SpineError as exc:
            if exc.payload["code"] != "UNKNOWN_RUN":
                raise
            opened, failed, assets = _open_test(home, runs, run_id)
        output, text = show_output(home, opened, failed, assets)
        emit(output, json_out=json_out, fallback=text)
    except (ValueError, OSError, DataError) as exc:
        _error(exc, json_out)


@results_app.command("cite")
def cite_result(
    run_id: str,
    metric: str,
    tool_output: str | None = typer.Option(
        None, "--tool-output", help="Id of one stored tool output, when a tool ran more than once."
    ),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """Quote exactly one stored fact; never recompute a metric."""
    try:
        require_metric(metric)
        home = AlphaSettings().data_dir
        runs = StoredRuns(home)
        runs.open(run_id)  # an unknown or changed run is refused
        citation = f"{metric}@{tool_output}" if metric in METRIC_OUTPUTS and tool_output else metric
        fact = fact_lookup(home)(run_id, citation)
        value = "null" if fact["value"] is None else str(fact["value"])
        if metric == "verdict":  # the letter stays in the JSON; the text shows the reading
            value = runs.listed(run_id).word(None, fact["value"]) + (
                f" (old grade: {fact['value']})" if fact["value"] else ""
            )
        caveat = " [too-few-trades]" if "too-few-trades" in fact["labels"] else ""
        tag = f"{metric}@{tool_output}" if tool_output else metric
        settings = (
            f" (1 of {fact['settings_count']} settings tried)" if "settings_count" in fact else ""
        )
        emit(
            fact,
            json_out=json_out,
            fallback=f"{value} [{run_id}:{tag}]{settings} ({plain_basis(fact['basis'])}){caveat}",
        )
    except (ValueError, OSError, DataError) as exc:
        _error(exc, json_out)


def _plain_audit(output: dict[str, Any]) -> dict[str, Any]:
    """Audit states in owner words: ok, flagged, not checked; the stored file keeps its codes."""
    words = {"PASS": "ok", "FLAG": "flagged", "NOT-CHECKED": "not checked"}
    audit = [
        {**item, "status": words.get(item.get("status"), item.get("status"))}
        for item in output.get("audit", [])
    ]
    return {**output, "audit": audit}


def _no_diagnostics_reason(manifest: dict[str, Any]) -> str:
    if manifest.get("command") == "ml_replay":
        return "this ML run has no diagnostics file; alpha report shows its stored numbers"
    return "diagnostics.json is unavailable; re-run alpha test for this spec"


def diagnose_run(run_id: str, json_out: bool = typer.Option(False, "--json")) -> None:
    """Read the automatic diagnostic pass and audit stored with a rule test."""
    try:
        run = StoredRuns(AlphaSettings().data_dir).open(run_id)
        # A setup run has no reading, so it has no diagnostic pass to show.
        if run.diagnostics is None or run.reading is None:
            if run.manifest.get("command") == "ml_replay":
                raise SpineError(
                    "NO_DIAGNOSTICS",
                    f"Run {run_id} is an ML replay. It has no diagnostics file.",
                    f"Run alpha report {run_id} for its stored numbers.",
                )
            raise SpineError(
                "NO_DIAGNOSTICS",
                f"Run {run_id} has no diagnostics.json.",
                f"Re-run alpha test with diagnostics enabled using the original spec for {run_id}.",
            )
        output = dict(run.diagnostics)
        from alpha_cli.spine.report_plain import plain_diagnose_lines

        lines = plain_diagnose_lines(output, run.reading, run.symbol)
        if run.file_check != CHECKED:
            lines = [run.file_check, *lines]
        emit(
            {**output, "reading": run.reading, "file_check": run.file_check},
            json_out=json_out,
            fallback="\n".join(lines),
        )
    except (ValueError, OSError, DataError) as exc:
        _error(exc, json_out)


def _run_paths(home: Path) -> dict[str, Path]:
    """Discover completed runs in the same precedence order as run lookup."""
    paths: dict[str, Path] = {}
    for directory in (*RUN_DIRS, "setup-studies", "setup-trades"):
        for manifest in (home / directory).glob("*/manifest.json"):
            if valid_run_id(manifest.parent.name):
                paths.setdefault(manifest.parent.name, manifest.parent)
    return paths


def flag_lookup(home: Path) -> FlagLookup:
    """Read stored diagnostic flags for cited runs; missing diagnostics have none."""
    paths = _run_paths(home)

    def lookup(run_id: str) -> list[dict[str, str]]:
        flags: list[dict[str, str]] = read_json(
            paths[resolve_run(run_id, paths)] / "diagnostics.json"
        ).get("flags", [])
        return flags

    return lookup


def fact_lookup(home: Path) -> Lookup:
    """Discover completed runs; read each cited run's facts once, on demand."""
    paths = _run_paths(home)
    cache: dict[str, dict[str, dict[str, Any]]] = {}

    def lookup(prefix: str, metric: str) -> dict[str, Any]:
        metric, _, output_id = metric.partition("@")
        require_metric(metric)
        run_id = resolve_run(prefix, paths)
        if metric in METRIC_OUTPUTS:
            fact = tool_fact(home, run_id, metric, output_id or None)
            manifest = read_json(paths[run_id] / "manifest.json")
            labels = manifest.get("spine", {}).get("labels", [])
            health = [label for label in labels if label.startswith("data-health-")]
            return {**fact, "labels": list(dict.fromkeys([*fact.get("labels", []), *health]))}
        if output_id:
            raise SpineError(
                "INVALID_CITATION", "Only tool facts take an output id.", "Run alpha results cite."
            )
        if run_id not in cache:
            cache[run_id] = {fact["metric"]: fact for fact in build_facts(paths[run_id])}
        if metric not in cache[run_id]:
            raise SpineError(
                "METRIC_NOT_STORED",
                f"Run {run_id} has no stored fact {metric} in its run folder.",
                "Cite tool facts with alpha results cite <run_id> <metric> --tool-output <id>.",
            )
        return cache[run_id][metric]

    return lookup


@results_app.command("check")
def check_answer(
    path: Path,
    json_out: bool = typer.Option(False, "--json"),
    allow_untagged: int = typer.Option(
        0, min=0, help="Tolerate this many untagged numbers as warnings."
    ),
) -> None:
    """Check a draft's tagged numbers, required labels and flags against stored facts."""
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        fail(unreadable_file(path, exc), json_out)
    try:
        home = AlphaSettings().data_dir
        result = check_text(text, fact_lookup(home), allow_untagged, flag_lookup(home))
        emit(result, json_out=json_out, fallback=render_check(result))
        if not result["ok"]:
            raise typer.Exit(1)
    except (ValueError, OSError, DataError) as exc:
        _error(exc, json_out)


@results_app.command("compare")
def compare_results(
    run_ids: Annotated[list[str], typer.Argument(help="Two to eight runs; first is base.")],
    metric: Annotated[
        list[str] | None, typer.Option("--metric", help="Metric; repeatable.")
    ] = None,
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """Compare stored values, differences and ratios, with bases and run labels."""
    try:
        result = compare_runs(
            run_ids, fact_lookup(AlphaSettings().data_dir), metric or DEFAULT_METRICS
        )
        emit(result, json_out=json_out, fallback=render_compare(result))
    except (ValueError, OSError, DataError) as exc:
        _error(exc, json_out)


def _daily_series(home: Path, run_id: str) -> book.DailySeries:
    """One stored rule test's walk-forward equity and exposure. No bar is read, nothing is run."""
    import polars as pl

    from alpha_cli.toolbox import inputs

    target = inputs.resolve(home, run_id)
    frame = target.table("stored_equity", "ts", "equity")
    stamps = target.dates(frame, "stored_equity")
    held: tuple[bool, ...] | None = None
    path = target.directory / "exposure_turnover.parquet"
    if path.is_file():
        try:
            rows = pl.read_parquet(
                path, columns=["start_ts", "end_ts", "net_exposure", "exposure_available"]
            )
        except pl.exceptions.PolarsError as exc:
            raise ValueError(f"Cannot read exposure_turnover.parquet: {exc}") from exc
        if rows["start_ts"].to_list() != stamps[:-1] or rows["end_ts"].to_list() != stamps[1:]:
            raise ValueError(
                f"Run {run_id}: stored exposure does not match the stored equity dates"
            )
        if all(rows["exposure_available"].to_list()):
            net = rows["net_exposure"].to_list()
            if any(value is None or value != value for value in net):
                raise ValueError(f"Run {run_id}: stored exposure has a missing value")
            held = (False, *(value != 0 for value in net))
    return book.DailySeries(
        run_id,
        tuple(ts.date() for ts in stamps),
        tuple(float(value) for value in frame["equity"].to_list()),
        held,
        tuple(reserve.read_labels(target.manifest)),
    )


@results_app.command("correlate")
def correlate_results(
    run_ids: Annotated[list[str], typer.Argument(help="Two to eight rule-test runs.")],
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """How stored runs moved together: correlation of daily returns, common days, overlap.

    Reads the stored walk-forward equity and exposure of each run. It runs no test and reads
    no bar. Under 60 common days it gives no correlation. Readings only, not advice."""
    try:
        home = AlphaSettings().data_dir
        if not 2 <= len(run_ids) <= 8:
            raise SpineError(
                "INVALID_RUN_COUNT",
                "Correlate needs 2 to 8 runs.",
                "Run alpha results correlate with 2 to 8 run ids.",
            )
        paths = _run_paths(home)
        ids = [resolve_run(run_id, paths) for run_id in run_ids]
        if len(set(ids)) != len(ids):
            raise SpineError(
                "DUPLICATE_RUN",
                "A run is named twice.",
                "Run alpha results correlate with different run ids.",
            )
        result = book.correlate([_daily_series(home, run_id) for run_id in ids])
        for run in result["runs"]:
            if reserve.SEEN in run["labels"]:
                run["reserve_sentence"] = reserve.SEEN_SENTENCE
        result["basis"] = "stored walk-forward equity (net of fees) and exposure of each run"
        emit(result, json_out=json_out, fallback=book.render_correlate(result))
    except (ValueError, OSError, DataError) as exc:
        _error(exc, json_out)
