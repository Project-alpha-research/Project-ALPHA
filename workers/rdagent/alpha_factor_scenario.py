"""RD-Agent scenario: the simulator and experiment-setting text RD-Agent sees as context."""

from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path
from typing import Any

import pandas as pd
from rdagent.scenarios.qlib.experiment.factor_experiment import QlibFactorScenario

from alpha_factor_data import current_universe
from alpha_factor_judge import DECLARATION_TEMPLATE


def current_funding_setting() -> str:
    run = os.environ.get("ALPHA_FACTOR_RUN_DIR")
    path = Path(run) / "factor_data/full/daily_pv.h5" if run else None
    if path is None or not path.exists():
        return ""
    receipt = path.parents[1] / "prepare-receipt.json"
    if not (receipt.exists() and "funding_sha256" in json.loads(receipt.read_bytes())):
        # prepare writes fixed-format frames, whose column index is stored as axis0.
        store: Any
        with pd.HDFStore(path, mode="r") as store:
            columns = store.get_storer("data").read_index("axis0")
        if not {"$funding_sum", "$funding_last", "$funding_count"} <= set(columns):
            return ""
    return (
        " Futures funding inputs: $funding_sum, $funding_last, $funding_count. "
        "Missing funding stays NaN, never zero or forward-filled; only settlements known "
        "before the day's midnight UTC close are included. Funding factors rank only names "
        "with a funding row that day; outcomes remain spot returns."
    )


class AlphaFactorScenario(QlibFactorScenario):
    _funding_text: str | None = None

    def get_runtime_environment(self) -> str:
        # Upstream runs `python runtime_info.py` through a conda-derived PATH; without conda that
        # PATH has no `python`. Run RD-Agent's own probe with the factor runtime's interpreter.
        import rdagent.scenarios.shared.get_runtime_info as info

        script = Path(info.__file__).with_name("runtime_info.py")
        result = subprocess.run(
            [os.environ["ALPHA_FACTOR_CODE_PYTHON"], str(script)],
            capture_output=True,
            text=True,
            check=True,
            timeout=120,
        )
        match = re.search(r"\{.*\}", result.stdout, re.DOTALL)
        if match is None:
            raise ValueError("RD-Agent runtime probe printed no JSON")
        return json.dumps(json.loads(match.group()), indent=2)

    @property
    def simulator(self) -> str:
        return (
            "A factor is judged by ALPHA's rank IC with inference and a cost-aware replay; there "
            "is no Qlib model. Decide at the close of UTC day d, fill at open d+1, hold daily "
            "(1 day), weekly (7 days) or monthly (28 days). Each clock uses non-overlapping "
            "screen windows phased at 2021-01-01. ALPHA canonical synchronized long-only replay "
            "(not Nautilus), top third equal "
            "weighted, against the equal-weight basket; 10 bps fee plus 6 bps slippage per side, "
            "365 days/year. " + DECLARATION_TEMPLATE + " "
            "For each factor add a proposal_metadata object with plain_summary: one sentence "
            "of at most 30 words saying what the number measures and what it expects, "
            "without formula symbols, variable names or code."
            " The conservative screen "
            "counts each new factor once; "
            "historical per-clock looks remain counted. A screened primary clock can pass only "
            "if the top third it would hold beat its bottom third before costs. "
            "Hold drifted weights between rebalances; residual trades are executed and charged. "
            "New frozen panels require 20 consecutive daily bars and a non-null factor to rank. "
            "Missing rows are null. Held missing names wait at last close, exit at the first "
            "resuming close, or lose 30% after 30 calendar days without a bar. Outstanding "
            "waits at panel end also lose 30%; this haircut is an assumption, not a measurement. "
            "A candidate must pass the declared primary screen, spread, costed"
            " replay and deflation. "
            "It is a lead for one owner-approved reserved-data check, never evidence by itself."
            + (
                " Include input_columns in proposal_metadata, a list of the panel columns the "
                "factor plans to read."
                if os.environ.get("ALPHA_FACTOR_DISCUSS") == "1"
                else ""
            )
        )

    @property
    def experiment_setting(self) -> str:
        panel_context = current_universe(include_panel_dates=True)
        if self._funding_text is None:
            self._funding_text = current_funding_setting()
        return (
            f"Binance USDT spot coins, daily bars: {panel_context} "
            "Prefix-invariance checks at quarter ends and 2023-12-24 detect some look-ahead, "
            "not all. Daily, weekly (7-day) and monthly (28-day) holding/rebalance clocks are "
            "fixed in advance; only a weekly or monthly pass can become a candidate. "
            "exploratory, not admitted, not yet confirmed." + self._funding_text
        )
