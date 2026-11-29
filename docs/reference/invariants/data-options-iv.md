---
owner: data layer
sources:
  - packages/alpha-data/src/alpha_data/options/pricing.py
  - packages/alpha-data/src/alpha_data/options/iv_core.py
  - packages/alpha-data/src/alpha_data/options/implied.py
  - tests/unit/test_options_pricing.py
  - tests/unit/test_options_implied.py
  - tests/unit/test_options_conventions.py
---

# Data layer invariants: options pricing and implied volatility

## Pricing and implied volatility

Pure-math modules, no data reads and no clock: `pricing.py` (closed-form models and greeks), `tree.py` and `tree_greeks.py`
(American tree), `iv_core.py` (day count, result types, root finder), `implied.py` (mid, closed-form solver, `solve_row`) and
`implied_american.py` (American solver). They live inside `alpha_data.options` so the solver can fill the row's `computed`
slot. The sources are in the module docstrings.

- Models: Black-Scholes-Merton (Black and Scholes 1973, the call formula; Merton 1973) for a spot with a continuous dividend yield, and
  Black-76 (Black 1976) for a forward. European exercise only here (American: next section). One constant volatility, constant rate and yield.
- Inputs are explicit: spot or forward, strike, years, rate and dividend yield (None for a forward). There is no default for
  the rate or the yield. The stored model name records which were used. Its format is stable and parseable:
  `<model>;r=<rate>;q=<yield or forward>;day_count=act365f;theta=per_calendar_day;vega=per_1.00_vol`. Split on `;`, then on
  the first `=`. The numbers are shortest round-trip float text. The `Greeks` schema is not changed, so stored hashes stay.
- Day count: ACT/365 fixed on calendar time. `years_between(snapshot_ts, expiry_ts)` takes two aware-UTC datetimes. The caller
  passes the exchange's expiry cut-off for the series in UTC (`expiry_time_utc`); the contract only has a date. A naive or
  non-UTC datetime is an error naming the field. An expiry before the snapshot is an error; an equal one is the typed
  outcome `zero_time_to_expiry`.
- Conventions: `vega` per 1.00 of volatility (divide by 100 for one point); `theta` per calendar day (times 365 for a year);
  `rho` per 1.00 of the rate. `delta` and `gamma` are with respect to the input underlying. Quotes are per share; the
  multiplier does not scale them. `rho` is in `ModelGreeks` only: the stored `Greeks` block has no rho field. Every
  `ModelGreeks` and `IvSolved` carries a `conventions` record with these units.
- Converting a provider's greeks before any comparison: theta per trading day = ALPHA theta * 365 / 252 (for a 252-day
  provider); vega per vol point = ALPHA vega / 100; rho per 1% = ALPHA rho / 100. Never compare unconverted numbers.
- Edges: pricing needs years > 0 and vol > 0, and vol * sqrt(years) must not be zero in floating point (a named error).
  As vol or time falls to zero the price tends to the discounted intrinsic on the forward, max(phi D (F - K), 0).
## Mid price and implied-volatility solver

- Mid price: `mid_price(quote)` is (bid + ask) / 2. A crossed, zero-width or zero-bid quote has no mid and returns its label
  (`crossed`, `zero_width`, `zero_bid`). A zero bid is never averaged; `solve_row` returns `no_mid` for it.
- Solver: safeguarded Newton with a bracket (bisection fallback) on volatility in [0.0001, 10.0]. A true volatility outside
  that interval is the typed outcome `implied_vol_outside_search_interval`, never a clamped number. The price is strictly
  increasing in volatility (vega > 0), so the root is unique.
- No-arbitrage bounds, with D = exp(-rT) and F the forward (F = S exp((r - q) T) for a spot): call max(D (F - K), 0) < C < D F,
  put max(D (K - F), 0) < P < D K. For a spot, D F = S exp(-qT). The inequalities are strict with no tolerance, so a price at
  or below intrinsic is always `price_outside_no_arbitrage_bounds`. A price a hair above intrinsic solves to a tiny
  volatility with very low vega, so it is labelled `low_vega` and not stored.
- Typed outcomes, never a silent NaN: `IvSolved` or `IvUnsolved` with a reason. Reasons: `price_outside_no_arbitrage_bounds`,
  `zero_time_to_expiry`, `american_style_needs_tree_inputs`, `implied_vol_outside_search_interval`, `did_not_converge`, `no_quote`
  and `no_mid`. A non-finite input raises `OptionsDataError` naming the field.
- Low confidence, exact rule: `iv_uncertainty = price_resolution / vega` at the solved volatility (vega per 1.00). The result
  is `low_vega` when `iv_uncertainty > 0.005` (half a vol point). With the default resolution of half a cent that is vega < 1.0.
- Computed block: `solve_row` fills only the `computed` slot (source `computed`, delta, gamma, vega, theta, iv) and only for a
  normal-confidence solve. The provided slot is never touched. A low-confidence or unsolved row comes back unchanged.
- American style: `solve_implied_vol(style="A")` returns `american_style_needs_tree_inputs`; use `solve_row` or
  `solve_american_implied_vol` (next section).

Known-answer tests: Hull's published prices and greeks, Haug's Black-76 value, put-call parity to 1e-10, every greek against a
central finite difference, the conventions record, the model-tag format, no mid for a zero bid, round trip of price to
volatility (error 1.6e-14 where confidence is normal), the zero and large
volatility limits, monotonicity, and Black-76 equal to BSM when the forward is built from the same inputs.

See also: [American style](data-options-tree.md)
