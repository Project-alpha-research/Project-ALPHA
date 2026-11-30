---
owner: domain core
sources:
  - packages/alpha-core/src/alpha_core/config.py
  - tests/unit/test_forecast_settings.py
---

# Core settings invariants

What must hold for the typed settings in `alpha_core` (`config.py`). The rest of the core rules live in
[core.md](core.md).

## Settings

- `AlphaSettings` reads `ALPHA_*` environment variables and `.env`. No setting builds
  an execution client. [research integrity § No live capital](research-integrity.md#no-live-capital).
- `data_dir` stays the authority for manifests, control state and sensitive metadata; `bulk_data_dir` may
  live on a separately pinned volume for public bulk datasets only.
- `forecast_hub_cache` and `forecast_local_only` are machine-local
  execution details: never put them in run ids, manifests or signal-cache keys. Kronos weight identity is
  model id plus revision. [ADR-0010](../../adr/0010-local-kronos-weights-offline-policy.md).
- `random_seed` (default 7) is a setting; research D0/D1 seeds are frozen, not derived from settings.
  [research integrity § Deterministic seeds and identity](research-integrity.md#deterministic-seeds-and-identity).
- Forecast settings (device, revisions, pretrain cutoff) are covered in [forecast § Settings and leakage](forecast.md#settings-and-leakage).
- A new setting is a field on `AlphaSettings` (`TID251` bans `os.environ`/`os.getenv`; old ones
  carry noqa) and never enters a run id or manifest if machine-local.
