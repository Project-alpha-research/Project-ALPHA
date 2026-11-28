"""Draw the five annotated result pictures for the README from made-up demo data.

Every picture comes from the product's own figure code. Nothing here draws a chart.
The data is built in a fresh temporary folder: the symbol DEMO, a fixed formula, no real run.
Use: uv run python scripts/readme_figures.py [--out DIR]
"""

from __future__ import annotations

import argparse
import json
import math
import random
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from alpha_cli.figures import available_figures, build_figure_spec  # noqa: E402
from alpha_cli.figures.rdagent_journey_figures import draw, quick_data  # noqa: E402
from alpha_cli.figures.variants import render_variant  # noqa: E402
from alpha_cli.spine.event_study_figure import draw_event_study  # noqa: E402
from alpha_cli.spine.run import run_idea  # noqa: E402
from alpha_cli.spine.spec import load_spec  # noqa: E402
from alpha_data.store import ParquetStore  # noqa: E402
from tests import figure_runs  # noqa: E402
from tests.fixtures.cli_fixtures import seed_store  # noqa: E402

DEFAULT_OUT = ROOT / "docs" / "assets" / "readme"


def _picture(rdir: Path, figure_id: str) -> bytes:
    manifest: dict[str, Any] = json.loads((rdir / "manifest.json").read_bytes())
    for entry in available_figures(rdir, manifest):
        if entry.definition.figure_id == figure_id and not entry.available:
            raise RuntimeError(f"figure {figure_id} unavailable: {entry.unavailable_reason}")
    spec = build_figure_spec(
        figure_id, run_id=rdir.name, rdir=rdir, manifest=manifest, data_dir=rdir.parent.parent
    )
    return render_variant(spec, "annotated", "png")


def _event_study() -> bytes:
    steps = range(21)
    paths: list[list[float | None]] = [
        [
            0.0
            if i == 0
            else 0.002 * i * (1 + 0.5 * math.sin(k + i / 3)) - 0.003 * math.cos(k * i / 5)
            for i in steps
        ]
        for k in range(16)
    ]
    mean: list[float | None] = [sum(p[i] or 0.0 for p in paths) / len(paths) for i in steps]
    drift: list[float | None] = [0.0004 * i for i in steps]
    lower: list[float | None] = [-0.004 * math.sqrt(i) for i in steps]
    upper: list[float | None] = [0.004 * math.sqrt(i) for i in steps]
    return draw_event_study(
        paths=paths,
        mean=mean,
        drift=drift,
        lower=lower,
        upper=upper,
        horizons=[5, 10, 20],
        primary=10,
        title="Demo setup: 16 separate occurrences (made-up data)",
        variant="annotated",
    )


def _quick_test(work: Path) -> bytes:
    totals, dated = work / "totals.parquet", work / "dated.parquet"
    pl.DataFrame(
        {"bucket": [1, 2, 3], "mean_outcome": [-0.004, 0.001, 0.006], "clock": ["weekly"] * 3}
    ).write_parquet(totals)
    rows = []
    for week in range(150):
        day = date(2020, 1, 6) + timedelta(weeks=week)
        slope = 0.001 * (day.year - 2019)  # a different spread each year, so the lines differ
        rows += [(day, b, slope * (b - 2) + 0.001 * math.sin(week + b)) for b in (1, 2, 3)]
    pl.DataFrame(
        {
            "date": [r[0] for r in rows],
            "bucket": [r[1] for r in rows],
            "mean_outcome": [r[2] for r in rows],
            "clock": ["weekly"] * len(rows),
        }
    ).write_parquet(dated)
    data = quick_data(totals, dated, "weekly")
    if data is None:
        raise RuntimeError("quick_data returned None for the demo tables")
    return draw("quick-test", data, False)


def _bell_nulls(path: Path) -> None:
    """Give the fixture's no-edge paths a bell shape, as real randomised paths have."""
    frame = pl.read_parquet(path)
    draw_one = random.Random(7).gauss
    frame.with_columns(
        pl.Series("statistic", [draw_one(0.0, 0.45) for _ in range(frame.height)])
    ).write_parquet(path)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    out: Path = parser.parse_args(argv).out
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="readme-figures-") as tmp:
        home = Path(tmp)
        seed_store(home, symbol="DEMO", n=400)
        ParquetStore(home / "store").write_provenance(
            "DEMO", source="fixture", adapter_version="1", parser_version="1"
        )
        idea = load_spec(None, rule="ma_cross", param=["fast=5", "slow=20"], asset=["DEMO"])
        result = run_idea(idea, home=home, quick=True)["results"][0]
        if result["error"] is not None:
            raise RuntimeError(result["error"])
        rdir = Path(result["run_dir"])
        null_root = home / "null-demo"
        null_dir = figure_runs.validate_run(null_root)
        _bell_nulls(null_dir / "nulls.parquet")
        pictures = {
            "result-price-trades.png": _picture(rdir, "price_signal"),
            "result-equity-drawdown.png": _picture(rdir, "equity_underwater"),
            "result-against-random.png": _picture(null_dir, "null_distribution"),
            "result-event-study.png": _event_study(),
            "result-rdagent-quick-test.png": _quick_test(home),
        }
        for name, png in pictures.items():
            (out / name).write_bytes(png)
            print(f"{name}: {len(png) // 1024} KB")


if __name__ == "__main__":
    main()
