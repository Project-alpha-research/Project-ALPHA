---
owner: command line control plane
sources:
  - apps/alpha-cli/src/alpha_cli/durable_lease.py
  - apps/alpha-cli/src/alpha_cli/job_capacity.py
  - apps/alpha-cli/src/alpha_cli/job_rows.py
  - apps/alpha-cli/src/alpha_cli/job_store.py
  - apps/alpha-cli/src/alpha_cli/home_db.py
  - apps/alpha-cli/src/alpha_cli/jobs_cmds.py
  - apps/alpha-cli/src/alpha_cli/reserved_slots.py
  - apps/alpha-cli/src/alpha_cli/confirm_cmds.py
  - apps/alpha-cli/src/alpha_cli/info_cmds.py
  - apps/alpha-cli/src/alpha_cli/provider_cmds.py
  - tests/unit/test_durable_job_lease.py
  - tests/unit/test_job_capacity.py
  - tests/unit/test_job_store.py
  - tests/unit/test_home_db_split.py
  - tests/unit/test_reserved_slots.py
  - tests/integration/test_control_cli.py
---

# Command line control plane invariants

What must not break when changing the SQLite file of the data home (`home_db.py`), durable jobs and leases, and the
reserved-period slots. The old control store (`ControlStore`, its schema, migrations and research-case tables) is gone
from the code; an old home's file still holds its tables, which no code reads, migrates or versions.
[ADR-0014](../../adr/0014-cli-owned-development-control-plane.md) is the dated record of the old design.

This page owns the roots `alpha project`, `alpha confirm` ([the final check](../project/reserved-period.md)), `alpha info`
and `alpha provider`. It also routes `alpha strategy-candidate`, whose rules are in [command line research](cli-research.md).

## One mutable authority

- `data_dir/control/workstation.sqlite3` is the only mutable authority for durable jobs and the ten reserved-period
  slots. Never attach workflow state by editing a run manifest.
- Only `alpha_cli` opens the database. The web and MCP surfaces never query it directly; they call CLI commands or
  supported `alpha_cli` seams. [ADR-0002](../../adr/0002-cli-sole-composer-subprocess-surfaces.md)
- Everything opens the file through `home_db.py`: it creates only the tables its caller declares
  (`CREATE TABLE IF NOT EXISTS`), never reads or migrates any other table and leaves `PRAGMA user_version` alone. An old
  home keeps working with no migration; a fresh home gets only the tables a caller declares.
- Refuse symlinks: the `control/` root and the database file must be real paths (`home_db.database_path`, and the
  read-only seam `home_db.read_only`, which never creates, migrates or writes).
- Every writable connection sets `foreign_keys=ON`, `busy_timeout=5000` and `synchronous=FULL`. WAL negotiation
  (`_enable_wal`) retries only `SQLITE_BUSY`, within the connection's existing `busy_timeout`, then restores it; any
  other error or an exhausted budget raises.
- Mutations are atomic transactions. Writers take `BEGIN IMMEDIATE`; multi-part projections read from one read
  transaction so they see one snapshot.
- JSON stored in the file goes through `home_db.canonical_json` and `home_db.json_object`: sorted keys, compact
  separators, finite values only, at most 65,536 bytes and 16 levels deep. Corrupt stored text fails loud.

## Owner authority

- Project-wide rule: [research integrity § Owner authority](research-integrity.md#owner-authority).
- The reserved-period final check (`alpha confirm run`) is not an owner-auth action: it has no challenge and no
  receipt. Its slots are two additive, insert-only tables in the same file (`reserved_slots._SCHEMA`, written only by
  `reserved_slots.py`) ([reserved period](../project/reserved-period.md#the-owners-confirmation)).
- The CLI has no owner-auth command group and no owner-auth store: enrollment and recovery left the product. Never
  give MCP or generic jobs an owner-auth capability.
- Owner confirmation grants no broker, order, holdout, paper-entry, risk-override or research-gate-override capability.

## Jobs, leases and capacity

- Qlib and Kronos work share one heavyweight capacity class of size 1 (`job_capacity.py`). `HEAVYWEIGHT_JOB_KINDS` also
  reserves `research:event-study` and `research:ml`, so generic job creation can never mint those kinds
  (`job_rows.RESERVED_JOB_PREFIXES` refuses `suite:` and `research:`).
- `job_store.py` owns the job lifecycle (`alpha project job-*`). A fresh home's `jobs` table has no foreign keys to
  `projects` or `experiment_specs`; an old home keeps the tables it has.
- `DurableJobLease` heartbeats every 5 seconds by default; intervals above 10 seconds are refused. Failed renewal or
  cancellation sends TERM to the whole process group, waits a grace period, sends KILL, and reaps the direct child.
- Lease liveness follows the process group, not the leader PID. Cleanup failure keeps the job non-terminal and the slot
  reserved; the caller joins the lease loop before publishing any later terminal state.
- Never treat a stored PID as proof. Stale reconciliation fails only non-research, non-native jobs, and a surviving
  orphan must be confirmed and reaped by an operator before relaunch. There is no automatic PID recovery.
- Event windows are bounded: a job read returns at most 500 events, with `event_total`, `events_has_more` and
  `events_truncated` saying what was left out.

## Approval-bound bytes

- No rule approval binds `durable_lease.py` or any store file any more; the binding decision is history
  ([ADR-0048](../../adr/0048-daily-rule-lane-binding-and-named-months.md)).
