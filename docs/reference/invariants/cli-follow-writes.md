---
owner: command line follow journal
sources:
  - apps/alpha-cli/src/alpha_cli/follow_journal.py
  - apps/alpha-cli/src/alpha_cli/follow_chain.py
  - apps/alpha-cli/src/alpha_cli/follow_source.py
  - apps/alpha-cli/src/alpha_cli/follow_update.py
  - apps/alpha-cli/src/alpha_cli/follow_update_check.py
---

# Command line follow writes and update

## What the writer refuses
Each refusal is a typed error with a stable code and plain words.

| Code | Refused |
|---|---|
| `FOLLOW_SESSION_NOT_AFTER` | a session date not after the last one: no inserts, no back-fill |
| `FOLLOW_CLOCK_BACK` | `written_at` earlier than the previous entry |
| `FOLLOW_SEQ_GAP` | a missing or moved sequence number |
| `FOLLOW_CHAIN_BROKEN` | an entry that does not link to the one before, or does not match its hash |
| `FOLLOW_STOPPED` | any write after `stop` |
| `FOLLOW_SECOND_START` | a second `start` |
| `FOLLOW_NO_START` | a first entry that is not `start` |
| `FOLLOW_BAR_TOO_LATE` | a `bar` written more than one day after its session |
| `FOLLOW_SESSION_AHEAD` | a session date later than the day of `written_at`: a day cannot be recorded before it happens |

- A `stop` may share the last session date, so a follow can be replaced on the day it started. It cannot be earlier.
- The first session entry may share the date of the `start` entry: a follow can start in the morning of the session it first records.
- A day not recorded in time can only be written as `missed`. The function that builds a `bar` entry refuses the late day.
- The `start` entry seals `market_calendar` (`""`: trades every day). Only it sets a `bar`'s window; the caller cannot.
  With a calendar the writer sets `must_write_by`, the next session's open from `alpha_data.sessions`; another value is
  `FOLLOW_DEADLINE_NOT_FROM_CALENDAR`. A `bar` before its session's close is `FOLLOW_BAR_BEFORE_CLOSE` (00:00 UTC next day
  with no calendar). A `bar` after the deadline (no calendar: `MAX_BAR_LATENESS_DAYS` after the close) is too late.
  `alpha follow update` refuses `FOLLOW_CALENDAR_CHANGED` if the store's calendar differs from the sealed one.
- `update` reads old bars through the one calendar home ([range rule](data-calendar.md#exchange-calendar-range)).
  A date after the last session is refused `FOLLOW_CALENDAR_RANGE`, in words with the supported range.

## Update (F2)
- `follow update <id>`, or bare / `--all` for every follow, reads the bars known at the clock. It downloads nothing. It refuses a stopped follow, a setup
  find (`FOLLOW_UPDATE_SETUP_NOT_BUILT`) and a follow whose stored spec no longer hashes to the frozen hash (`FOLLOW_SPEC_CHANGED`).
- One entry per session. A second run on the same session writes nothing and says so. The replay check still runs and is shown.
- Decide on the close of session t from bars up to t. The paper fill is the open of t+1. The update that first sees that bar books it.
  The test `no decision changes when later bars arrive` replays every prefix of a series.
- The engine step is `_runner.run_full_backtest`, the call the rule test makes, with the spec from `assemble_run_spec`. It is never
  `run_idea`: no run folder, no ledger row. `spine/run.py` and `_runner.py` are unchanged, so no run id moved.
- The first forward session is the first whose close is after `started_at`. Bars before it only prime the indicators.
  The follow starts flat. A rule already long at the start is not bought: the paper book waits for the next entry signal
  (a decision that is not long, then a long one). No trade, return or date from before the start is written.
- `late`: the session has closed and its bar is not stored. No decision. The session stays `late`: one entry per session.
- `missed`: written after the next session's open (crypto: more than a day after the session), or a skipped older session. The entry
  says what the rule "would have signalled". There is no paper order. A skipped session is never back-filled as a normal entry.
- A pending order from a normal entry still fills at the next stored open, even if the entry after it is `missed`.
- Each entry holds `decision` (words), `readings` (the rule's operands), `fills`, `book` (cash, units, pending order, equity,
  percent, fees), `bar_hashes` (hash of all bars up to the session), `latest_bar_ts` (a forward bar only), `engine_code_sha256`, `replay`.
- Paper size is a percent of a paper account of 10,000, a fixed share, not compounded. Fees are the rule test's `fee_bps`. Slippage
  is in the engine fill price. Long only. A cash dividend is booked for a position held before the ex date, on the engine's basis:
  units held before the ex-date open, cash at the pay date, only when known (`knowledge_time`). A dividend the store learns late is
  booked at the first update that sees it, never in an older entry. No carry. `follow show` states these terms and a rule long at the start in plain words.
