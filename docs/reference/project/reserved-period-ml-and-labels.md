---
owner: project layer
sources:
  - apps/alpha-cli/src/alpha_cli/ml_input.py
  - apps/alpha-cli/src/alpha_cli/toolbox/inputs.py
  - tests/unit/test_research_reads_are_cut.py
---

# The reserved period: ML input, labels and the rest

Part of [the reserved period](reserved-period.md). The shared boundary, `Hold` and sentence are described in
[what locks it out](reserved-period-locks.md).

### Locks it out: crypto research reads, ML input and forecasts

Research cases were removed; the crypto reads they used remain and still cut. Decision:
[owner-decisions-6.md](owner-decisions-6.md#2026-11-23-remove-the-old-research-case-machinery-export-first).

- Crypto research reads (the alpha research commands, data audit and D1/D2 engines were removed): the crypto crowding and
  hedged-basis reads cut at the same boundary and say so. The crypto reads drop rows inside the
  parquet scan: Bybit rows by their stamp, Binance spot bars when they close after the boundary. `alpha strategy-candidate run` (the sandbox-only
  hedged-basis candidate of ADR-0033) cuts at 2023-12-31 by default and caps a later `--as-of`; it records `reserve` and the label. Its count reads time
  columns only, up to the user's cut-off.
- ML input and forecast evaluation: `alpha ml export-input` (`ml_input.py`) and `alpha forecast eval` use the same `Hold`,
  cut-off and sentence. A Qlib bundle with held-back bars gains `reserve.json`; with none it is unchanged. `alpha ml prepare` copies that file into
  the exchange, and `alpha ml replay` records `reserve` and the label on its run; a later replay `--as-of` is recorded as 2023-12-31.
  Labels and fold targets come from the cut panel only, so the last panel session has no label. `alpha forecast run` stays forward use: its
  manifest records `use: forward` (not part of the run id), and `alpha report` shows it; an older run shows "not recorded".
- The owner's confirmation is the one way to open the period: [below](reserved-period.md#the-owners-confirmation).

### Only labels it

- Older rule runs that saw the date, and `alpha tool` on them: the label `reserved-period-seen`. Nothing is rewritten. The label is derived when the
  run is read, from its last bar date and the lack of a hold-back record (`toolbox/inputs.py`, `alpha results show`).
- A descriptive check that reads reference series published later never reads the held-back period:
  [descriptive reference reads](../invariants/cli-checks.md#descriptive-reference-reads).

### Holds nothing back

These still read bars from the date on.

- Still to cover. Do not assume these hold anything back:
  - `alpha scan check`: the alert watcher is forward use, so it reads the latest bars on purpose (tested:
    `test_alert_check_is_forward_use_and_still_reads_the_latest_bar`).
  - `alpha backtest holdout` is the revealed holdout itself.
  - `alpha strategy-candidate run --analysis holdout`: it reads its own sealed window as given, and that window may lie past the boundary. Owner to decide.
- Label only (display or forward use): `alpha chart`, `alpha data` reads, the assistant context.
- Exempt (forward paper use): `alpha follow`.
- Data health (`alpha data health`, and `--check-data` on a rule test or setup) checks every stored bar, the held-back ones too.
  The verdict that can stop a run covers the rows a test may read.
  A problem found only in held-back rows is stated ("N problems in held-back rows, not used") and does not stop it.
  Its verdict can label or stop a run; its numbers do not enter a result, and neither its verdict nor its fingerprint enters an identity.

## What is open

- The commands under "Still to cover": each should hold the period back or label it. Not built. Open: archived runs scored on held-back bars before
  this change are not relabelled; only rule runs derive `reserved-period-seen`. Stored hypothesis scans and backtest runs carry no last-bar
  date in a common place, so a read-only label on display needs its own design.
- Only the owner's request opens the period, one frozen rule test at a time ([above](reserved-period.md#the-owners-confirmation)). Setup Lab runs and
  RD-Agent factors cannot be confirmed yet.
- Guard: [a structural test](../../../tests/unit/test_research_reads_are_cut.py) checks every `load_bars`, `load_dividends` and `read_bars` call.
  Its `as_of` must come from the reserve (`reserve.CUTOFF`, a `Hold`'s `as_of`, or a helper parameter that every caller fills so). Every other
  read is listed as `exempt:` (forward use, display, verification) or `open:` (a known leak, with the change that fixes it). A new unlisted read
  fails, and so does a stale entry. A polars read of a bars store file is allowed only where listed. It does not see other readers (for example
  `PointInTimeSource`, the crypto bulk artifacts) or callers outside the package; its docstring lists these limits.
