---
owner: data layer
sources:
  - packages/alpha-data/src/alpha_data/context/osap_portfolios.py
  - packages/alpha-data/src/alpha_data/context/osap_catalogue.py
  - packages/alpha-data/src/alpha_data/context/free_http.py
  - apps/alpha-cli/src/alpha_cli/context_free_cmds.py
---

# Data layer invariants: published factor returns

## Published factor returns (Open Source Asset Pricing)

Added 2026-11-19. Reference series for the question "is my strategy just a known published factor?". Inputs only: no
statistic is defined on them and no research command reads them. Source: Chen and Zimmermann, "Open Source
Cross-Sectional Asset Pricing" (openassetpricing.com); data on Hugging Face `OpenSourceAP/CrossSection`, one branch per
release (`Data-Release-2026.10`; older ones are `2025.10`, `2024.10` and so on). The dataset card states CC BY 4.0;
the code repository is GPL-2.0. Attribution is in `research/library/imported/osap/README.md`.

- **Files used.** `SignalDoc.csv` (the signal table) and `Portfolios/Full Sets OP/PredictorLSretWide.parquet`: column
  `date`, then one `Float64` column per predictor acronym (212 in release 2026.10), 1,200 rows. The long-short portfolio
  follows the original paper. Release 2026.10 holds 175,529 returns, 1926-01 to 2025-12; a null means no return.
- **Unit.** Percent in the file (5.0 = 5%). Mapped to decimals by dividing by 100 once.
- **Month.** The source stamps each month with its last trading day. Stored `month` is the calendar month end.
- **Layer 1, `known_from`.** The later of 12:00 UTC on the day after the month ends and 00:00 UTC on the day after the
  release date of the vintage that holds the value. The files carry no release date, so `pull-osap-portfolios` requires
  `--released`, which a person types: it may not be earlier than the newest month in the file plus
  one day, and the stored `.json` records "release date supplied by the operator". Find the true date on the release
  page at openassetpricing.com or in the Hugging Face commit history of the release branch.
  `known_basis` is `release` or `month-lag`. Every row of a vintage uses that vintage's date: a revised value
  was not known before its release, so a read as of an earlier time sees nothing from it.
- **Layer 2, `published_year`.** The signal's publication year from the signal table, stored on each row, so a reader can
  split before and after publication. Year only: the source gives no sample-end rule finer than that.
- **Vintages.** Each release is its own file, `context/osap/portfolios/<release>.parquet`, with a hashed `.json`
  (release, release date, file URLs, licence, unit, rule). A new release is stored beside the old one; nothing is
  overwritten. A re-pull of a stored release that differs is refused (`new release`); an identical one is a no-op.
  `show-osap-portfolios --as-of T` uses the newest vintage with any row known at T, names it, or pins one with `--release`.
- **Fails loud.** Non-finite returns, duplicate or disordered months, a date that is not a month end, a column that is
  not a predictor in the signal table, a changed signal-table header, a release id that is not `YYYY.MM`, a future
  release date. Release 2026.10 uses CRSP v2 and revises 26 of 212 predictors against 2025.10 (its release notes).
- **Network.** `free_http` only: generic agent, 30 s timeout, one request per second. Its data files answer with a
  redirect to a signed host, so `Client.get_following` follows at most three redirects, https only, default port, no credentials in
  the address, to `huggingface.co` or `*.hf.co` (exact host match on the parsed name; the start address is checked too);
  any other host is refused. The caller passes the list, so no other source follows redirects. Only the generic agent
  header is sent.
- **Reserved period.** No research command reads these series. A future read must use `read_known` (same
  `as_known_events` cut-off) and stop at the reserved day from `alpha_core.reserve`, with no date typed in the reader; it
  must not add a second path. The series run to 2025-12, past the reserved day, so the stop is required.
