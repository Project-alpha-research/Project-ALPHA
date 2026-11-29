---
owner: command line follow journal
sources:
  - apps/alpha-cli/src/alpha_cli/follow_journal.py
  - apps/alpha-cli/src/alpha_cli/follow_chain.py
  - apps/alpha-cli/src/alpha_cli/follow_store.py
  - apps/alpha-cli/src/alpha_cli/follow_source.py
  - apps/alpha-cli/src/alpha_cli/follow_cmds.py
  - apps/alpha-cli/src/alpha_cli/follow_update.py
  - apps/alpha-cli/src/alpha_cli/follow_update_check.py
  - apps/alpha-cli/src/alpha_cli/follow_replay.py
  - apps/alpha-cli/src/alpha_cli/follow_book.py
  - apps/alpha-cli/src/alpha_cli/follow_show.py
  - apps/alpha-cli/src/alpha_cli/follow_today.py
  - apps/alpha-cli/src/alpha_cli/follow_counts.py
  - apps/alpha-cli/src/alpha_cli/spine/book.py
  - apps/alpha-cli/src/alpha_cli/nightly_follow.py
  - apps/alpha-cli/src/alpha_cli/nightly_refresh.py
  - tests/unit/test_follow_separation.py
---

# Command line follow invariants

Rules for `alpha follow`. A tested idea is followed on paper as new bars arrive. Options are in the
`uv run python scripts/commands_reference.py`. F1: the frozen record and the journal. F2: [`follow update` for a followed
rule test](cli-follow-writes.md). F3: [`follow today` and the nightly steps N4 and N0](cli-follow-checks.md).
A followed setup trade is updated like a rule test (below). A setup find or a factor cannot be updated. Every screen says "paper".

## Separation (the integrity rule)
- `<data_dir>/forward/` is one-way. Research writes nothing there and reads nothing from there.
- Only the modules on the explicit `READERS` list in `tests/unit/test_follow_separation.py` may name the follow store
  modules or open a path under `forward/`. Today that is the sixteen `follow_*.py` modules, each with a one-line reason in `READER_REASONS`,
  and `home_backup.py`: `alpha home backup` copies every file of the home byte for byte, parses no journal and feeds no research result.
  A new reader (a Today page) is added on purpose, in review.
  The nightly modules and `next_cmds.py` are not readers: they call `alpha follow ...` as child commands, or `follow_counts`.
- The guard reads source text under `apps/*/src`, `packages/*/src` and `workers/`. It also fails on the store's file names
  (`journal.jsonl`, `follow.toml`), `FOLLOW_DIR`, `AlphaFollowV1`, a name glued from parts (`"for" "ward"`), and a module that
  lists every folder of the data directory (`home` or `data_dir` with `iterdir`, `rglob`, `os.walk`, `copytree`, or a `glob` that starts with `*`).
  It proves itself with fixture strings, not an edit of real modules. It is a text guard: a path built at run time from
  other words is not caught.
- `follow start` and `follow update` write no trial-ledger row, change no research record and write no file outside `forward/`.
  A follow is not a trial. Choosing what to follow is still a selection; later builds count it where the owner sees it.
- Forward use reads the newest bars on purpose, as `alpha scan check` does, only through `follow_source`. `start` reads one bar per
  asset, only to record its hash. `update` reads the bars known at the clock. Research commands keep their cut-off. No forward module
  adds a reserved date or bypasses a cut-off helper.
- The start entry carries bar hashes and no bar dates, so no timestamp from before the start is written.

## The follow record
- `forward/<follow_id>/follow.toml` is written once and never edited. `follow_id` is the first 12 hex characters of a hash of the rest.
- Fields: `kind` (`rule_test`, `setup_find` or `setup_trade`), `source_id` (the run id or find id), `spec_sha256`, `card_id` (the idea card, if any),
  `assets`, `paper_account_percent`, `started_at` (aware UTC), `version`, `supersedes`.
- A factor is refused: "Following a factor is not built yet."
- Size is a percent of a paper account. The default is 10. It must be above 0 and at most 100.
- An edited record no longer matches its id. Every read checks this and fails loud.

## Versions
- Changing a followed idea is never an edit. The idea is the linked idea card. Without a card, the idea is the source:
  the same rule test or setup find (`kind` and `source_id`). Two different tests without a card are two ideas, because
  nothing stored links them. Link a card to make them one idea.
- `follow start` on the same spec, assets and size of an active follow returns that follow. Nothing is written.
- A different spec, asset set or size for the same idea makes a new follow: `version` plus one and `supersedes` set.
  The old follow gets a `stop` entry. Its folder is kept. The text says the forward clock restarts.
- The new follow is written first. A crash can leave two active follows. It cannot leave none.
- Starts take one lock (`forward/.start.lock`), so two starts at once of one spec make one follow.

## The journal
- `forward/<follow_id>/journal.jsonl` is append-only. One line is one entry.
- Entry fields: `seq` (from 1), `session_date`, `written_at` (aware UTC, from an injected clock), `kind`
  (`start`, `bar`, `missed`, `late`, `stop`), `bar_hashes` (latest bar hash per asset), `payload` (free object),
  `prev_hash`, `entry_hash`. The hash is SHA-256 of the canonical entry without `entry_hash`. The first `prev_hash` is 64 zeros.
- `start` and `stop` come from F1. `update` writes `bar` (a normal session entry), `late` and `missed`.
- The start entry's payload names its `follow_id`. A journal moved into another follow's folder fails every read.
- The clock is passed in. Append takes an exclusive lock, checks the whole chain, writes one line and syncs it. Then, under the same lock, it
  replaces `forward/<follow_id>/head.json` (`entries` and `head`, the last entry hash) atomically.

## Repair
A last line that was not written to its end (a crash or a full disk during an append) is `FOLLOW_PARTIAL_LINE`. Every read
and every append fails loud on it. Nothing repairs it on its own, and no data is dropped. The owner repairs it:
1. Copy the whole follow folder to a safe place. Keep the copy.
2. Remove only the incomplete last line of `journal.jsonl`, then run `alpha follow verify <id>`. The chain verifies.

## Setup follow
- `follow start --trade <id> [--asset A]`: kind `setup_trade`, one asset, long only; a short setup or one with context is refused.
  The start entry keeps the study's `setup` (ids, labels, costs, exits). `update` runs the study's own code on the bars up to each
  close: a trigger on the last bar is an order for the next open; stop and target fill at the study's prices.
## Replay check
- Each run replays the frozen rule over warm-up and forward bars and compares the journal with it: decision, readings, fills,
  `engine_code_sha256`, and the hash of the bars up to each session.
- `replay.agrees` is true only if nothing differs. `differences` names the session and what changed. `bars_changed_from` is the first
  session whose stored bars hash differently. The journal is never rewritten. The paper book stays as recorded.
- `missed` and `late` entries are compared on bars only. An engine change shows as `agrees = false`, never as a silent new number.

## Book
- `follow book [--json]` shows every active follow as a share of ONE paper account: each size, the total, and the sum per asset
  (two follows of one asset add up; "in the market now" counts open paper positions). Above 100% it prints one plain line.
- It reads through `follow_store` and `follow_today` only, inside `follow_cmds.py`; it writes nothing. The sums are in `spine/book.py`,
  which is not a reader. Sizes are the fixed paper sizes, not marked to market. An unreadable follow is named and not counted.

## Commands
- `follow list`, `show`, `verify` and `today` are safe reads. `follow start`, `update` and `stop` are owner-only in the generic launcher.
- `follow show` prints the record, the entries by kind, the newest 20 entries (`--all`, `--last N`) as plain sentences, with
  readings in plain words (`follow_labels.py` is the one label map), the paper equity numbers and the newest replay check.
- `follow list` shows one state per follow. Ids may be a unique prefix of at least four characters.

See also: [cli-follow-writes.md](cli-follow-writes.md), [cli-follow-checks.md](cli-follow-checks.md)
