---
owner: development tooling
sources:
  - scripts/gate.py
  - scripts/gate_components.py
  - scripts/gate_doctor.py
  - scripts/gate_select.py
  - scripts/fs.py
---

# Scripts code map

Split by heading from [checks § Scripts code map](checks.md#scripts-code-map) to keep that page in
its byte budget.

The developer and CI tooling: the gate (`gate.py`: the fast local check, CI job steps, quant
sweeps), test selection, the file-system tools (`fs.py orient|search|map|see|pack`), generators for
committed documents, OpenAPI checks and the agent hooks. Scripts are top-level modules on the
mypy and pytest path, not a package; the harness scripts are standard library only. They never
read owner data, credentials or hidden tests.

- Protected files (change only in a reviewed pull request that lists them): `scripts/gate*.py`,
  `scripts/git_guard.py`, `scripts/harness_*.py`.
- Where things are: `gate.py` + `gate_components.py` (CI job steps) + `gate_doctor.py` (the doctor and
  its machine section) + `gate_select.py` (tests that
  import a changed file through the grimp import graph, nearest first within `SELECTION_BUDGET_SECONDS`;
  a text search for scripts and test helpers); `fs.py` with `fs_orient.py`, `fs_search.py`; printers made on demand
  (nothing stored): `roadmap_index.py`, `status.py`, `commands_reference.py`; generators `generate_web_openapi.py`, `check_openapi_operations.py`;
  machine setup: `setup.sh` (wraps `setup_rdagent.sh`) and the machine section of `gate.py doctor` (`gate_doctor.py`)
  ([development loop](../operations/development-loop.md#set-up-a-fresh-machine)).
- Tests: `tests/unit/test_gate_*.py` (the doctor's machine section is `test_gate_machine_doctor.py`),
  `test_setup_script.py`, `test_git_guard.py`, `test_fs_*.py`, `test_roadmap_index.py`,
  `test_commands_reference.py`, `test_claude_harness_*.py`, `test_mutation_*.py`, `test_code_size.py` (the size limit)
  and `test_complexipy_snapshot.py` (the readability limit; both
  [code size and readability](code-size.md)) (all in `tests/unit/`).
- Check: `uv run python scripts/gate.py check` (its mypy step covers the harness scripts listed in
  `gate.HARNESS_SCRIPTS`; a new script is type-checked through its test's import).
- A stored generated file has a `--check` mode and a freshness test. Prefer a printer that stores nothing.
- A unit test for every new script or subcommand, with throwaway git repositories where it reads git.
- Stored generated outputs are committed with the change (the capability matrix, the OpenAPI classification).
