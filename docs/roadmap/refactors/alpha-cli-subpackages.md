# Restructure the flat alpha_cli package into subpackages

**Risk:** H

## Scope

`apps/alpha-cli/src/alpha_cli/` holds many top-level modules beside the subpackages `spine/`, `toolbox/`
and `figures/`. These commands count the top-level modules and map the workspace:

```sh
ls apps/alpha-cli/src/alpha_cli/*.py | wc -l
uv run python scripts/fs.py map apps/alpha-cli
```

`main.py` holds the one command registry (`GROUPS` and `COMMANDS`) as module-path strings. The `-m`
targets are `MODULE_TARGETS` in `tests/unit/test_cli_registry.py`, plus `alpha_cli.rdagent_factor_eval`,
which guarded RD-Agent worker files start (pinned).

## Why

A large flat package shows little structure: which modules belong together, and which are the public
seams, is mostly learnable by reading imports.

## What moving a module touches

- **Public seams.** The modules that
  [Allowed alpha_cli imports](../../reference/invariants/mcp.md#allowed-alpha_cli-imports) lists, and
  those this command shows `alpha_web` and `alpha_mcp` importing:
  `git grep -h 'from alpha_cli' -- apps/alpha-web/src apps/alpha-mcp/src | sort -u`.
- **Import contracts.** The import-linter contracts in `pyproject.toml` also name `alpha_cli` modules
  (the layer fences and the kept-features contract); a move renames the module there in the same change,
  under the [owner yes](../../reference/project/owner-decisions-6.md#2026-11-26-refactor-the-whole-product-through-the-team)
  of 2026-11-27, "Yes, for that edit only".
- **Approval binding.** Stored research approvals hashed four research modules under the label
  `alpha_cli/<name>.py`. The code that recomputed that hash went with research_cmds.py, so a move no
  longer has a binding to edit. No daily-rule approval binds an `alpha_cli` file any more.
- **Run identity.** `_identity.execution_fingerprint` labels each file by its package-relative path,
  so every move changes new runs' execution fingerprint (as any `alpha_cli` edit does).
- **Tests.** Many test files import `alpha_cli` modules by path, and many patch module attributes by
  string.

## Plan: small steps

1. **Written, Proposed:** [ADR-0058](../../adr/0058-alpha-cli-folders.md) names the target folder of each
   top-level module, the public seams, the pinned files and the move rules.
2. **Done:** `tests/unit/test_cli_registry.py`.
3. **Move one domain per change** with no re-export shims (update importers in the same change; shims
   would double the module count): start with a small domain (the assistant one). Proof: the registry test,
   `alpha --help` output identical before and after, `lint-imports`, `gate.py check --all`, smoke.
   The fingerprints a move changes are in the ADR's consequences.
4. **No bound modules are left to move last:** the approval bindings ended with native-binding-gone and
   research-commands-gone. Pinned files stay ([rule 10](README.md#rules-for-every-refactor-change)).

## Recommendation

Phase 4 of the [refactor page](README.md#phases-and-the-critical-path): move orders are written from
[ADR-0058](../../adr/0058-alpha-cli-folders.md).
