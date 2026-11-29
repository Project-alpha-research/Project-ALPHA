---
owner: command line follow journal
sources:
  - apps/alpha-cli/src/alpha_cli/follow_chain.py
  - apps/alpha-cli/src/alpha_cli/follow_cmds.py
  - apps/alpha-cli/src/alpha_cli/follow_today.py
  - apps/alpha-cli/src/alpha_cli/follow_counts.py
  - apps/alpha-cli/src/alpha_cli/nightly_follow.py
  - apps/alpha-cli/src/alpha_cli/nightly_refresh.py
---

# Command line follow verify, today and nightly

## Verify
- `alpha follow verify <id>` recomputes the chain and the same rules. It reports the first break by entry number and exits 1.
- A flipped byte, a removed middle line, a reordered line and an unreadable line are each found.
- The journal is compared with `head.json`. Fewer entries than the head names is `FOLLOW_TRUNCATED` (a removed last line,
  or a shorter valid chain in place of the file). Another hash at the head number is `FOLLOW_CHAIN_BROKEN`. A missing
  `head.json` counts as a head of 0 entries.
- The head may be one entry behind: a crash after the line was synced and before the head was replaced. That verifies,
  and the next append stores the head again. More than one entry ahead of the head is `FOLLOW_TRUNCATED`.
- `written_at` later than the verifier's clock is `FOLLOW_WRITTEN_AHEAD`. A record with no start entry is `FOLLOW_NO_START`.
  A journal from another follow is `FOLLOW_WRONG_FOLDER`.
- Not covered by `verify` alone: the journal and `head.json` rewritten together (the third anchor, below, catches it), and an
  external timestamp. The threat is an accidental back-fill, not a forger. `verify --entry N` prints the hash of entry N.

## Today (F3)
- `follow today [--json]` reads the journals only. It computes no decision, calls no engine and writes nothing (a test lists the
  home before and after). Stopped follows are left out.
- One row per active follow, in groups: NEW SIGNAL (the newest entry is an order for the next open), OPEN PAPER POSITION,
  NOTHING TODAY, LATE OR MISSED (newest entry `late` or `missed`, no entry for the newest closed session, or an unreadable journal), WAITING.
- A row has the idea's name (the card sentence, else the test's name), the asset, the decision in words, the rule's readings, the paper
  position and equity change, the session date and its age ("as of the close of D; 1 session ago").
- The header gives the newest closed session per market (the calendar sealed in the start entry; no calendar: 00:00 UTC) and how many
  follows are behind it. JSON keys: `as_of`, `groups`, `rows`, `behind` (also `markets`, `followed`).
- `alpha next` adds one line when follows exist; `alpha idea file` lists the follows naming a card (`follows_of_card`). Both call `follow_counts` only.
- `today` is a safe read in the generic launcher. `follow update` stays owner-only.

## Nightly (N4, N0)
- N4 runs `alpha follow update --all --json`, then `follow today --json`, then `follow verify <id> --json` per follow.
  It runs only when a follow is active. With none it is "not run: nothing is followed" and is not a path.
  Blocking: non-zero exit, time out, bad JSON, a failed `verify`, the third anchor. Minor: a late or missed newest entry, a replay that
  does not agree. A decision such as "would sell" is never a defect.
- Third anchor: each record keeps, per follow, the entry count and chain head from `verify`. The next night, entry N of the journal
  must still have the old hash, else the blocking defect "journal history changed since the last nightly record".
  A cut below the old count is the same defect. The first night has no earlier anchor: no alarm; the step says so.
- N0 (`refresh_followed = true`, default off) runs `alpha data pull` once per asset of an active follow, before N4. Never another asset.
  The command comes from the store's provenance (`ccxt:<exchange>`, `yfinance`, `stooq`, `tiingo`, `alpaca` with its identity), from
  the first stored bar. It ends at the newest closed day: the run's UTC date for `yfinance` (exclusive end) and `ccxt` (live candle
  dropped); the day before it for `stooq`, `tiingo`, `alpaca`. A forming bar is never asked for. A named store gets `ALPHA_DATA_DIR=<folder>`.
- N0 runs `alpha data pull ... --json`. The pull freezes the stored series first ([freeze before replace](data-freeze-before-replace.md)),
  reuses an identical snapshot, and prints the snapshot id and the counts of bars added, removed and revised. N0 reads that JSON; it runs
  no snapshot command and compares no bars itself. Exit code 3 means the freeze failed and nothing was replaced: the blocking defect
  "could not freeze <asset> before the refresh" for that asset. Exit code 4 means a failed replace could not put the old bytes
  back; reads of that asset refuse until the named repair runs: the blocking defect "the refresh of <asset> broke its stored series".
  Other assets go on. No snapshot is ever deleted or rewritten.
- A revised or dropped old bar is the minor defect "the provider revised history for <asset>: first changed bar <date> (<columns>)". It
  names the snapshot that holds the earlier series and the command to list it (`alpha data snapshots`). No price is printed. No key is
  read, printed or logged; stderr is scrubbed. Any other failed pull is a minor defect; N4 then writes `late` or `missed`.
- Evidence: a pull that added bars is `computed`; one that added none is `reused` ("no new bar"); a result N0 cannot read is a minor defect.
