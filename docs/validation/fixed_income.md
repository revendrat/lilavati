# Validation: fixed income engine (`core/fixed_income.py`)

Audited 2026-11-19; day counts and compounding added 2026-12-10. Tests:
`tests/reference/test_fixed_income_reference.py` (44 tests), `tests/reference/test_daycount_reference.py`. The
tolerances below are the worst errors measured in this session over the test cases. They are not
bounds derived for all inputs. QuantLib 1.44 is a test-only dependency.

## `analyze_bond`

Conventions: annual decimal rates; `ytm` compounded `frequency` times a year; valuation on a
coupon date (no accrued interest, so clean = dirty; maturity must be a whole number of coupon
periods, stubs/accrued not modelled); `frequency` a positive integer; price and DV01 in `face_value`
units; durations in years; convexity annualised (years²); DV01 = D_mod · P · 1e-4, positive.

| Check | Reference | Tolerance achieved | Status |
| :--- | :--- | :--- | :--- |
| Price, 6 bonds (annual / semiannual / quarterly / monthly; par, premium, discount, zero) | QuantLib `BondFunctions.cleanPrice`, `Compounded`, 30/360, settle on issue date (accrued = 0) | 2.8e-15 rel | pass |
| Macaulay and modified duration, same 6 bonds | QuantLib `BondFunctions.duration` (Macaulay, Modified) | 1.4e-15 rel | pass |
| Convexity, same 6 bonds | QuantLib `BondFunctions.convexity` (annualised) | 2.8e-15 rel | pass |
| DV01 vs central finite difference of QuantLib prices at ±1bp | QuantLib prices | 1.1e-6 rel (O(h²) difference-scheme error, 30y bond) | pass |
| DV01 vs QuantLib `basisPointValue` | QL BPV = −D·P·h + ½·C·P·h², the signed second-order estimate of P(y+1bp) − P(y) | 1.8e-15 rel after removing the ½·C·P·h² term | pass (definitions differ; documented) |
| Zero-coupon closed forms: D_mac = T, D_mod = T/(1+y/f), C = n(n+1)/(f²(1+y/f)²) | Fabozzi, *Bond Markets, Analysis and Strategies* | 1.4e-16 rel | pass |
| Par bond prices at 100 for f = 1, 2, 4, 12; 300-year par bond D_mac → (1+y)/y | textbook identities | 9.0e-15 rel; 9.2e-6 years | pass |
| Price falls and is convex in yield (80-point grid, 0.1% to 20%) | property | strict | pass |
| Second-order Taylor (duration + convexity) for a 50bp shock | property | 8.8e-5 of price | pass |
| 0 < D_mod < D_mac < maturity; price and DV01 scale linearly with `face_value` | property | 1.5e-16 rel | pass |
| Field descriptions said "per 100 par" for price and DV01 | n/a | n/a | **fixed** (docs): values are in `face_value` units |
| Off-cycle maturity (e.g. 5.2y semiannual is priced as 5.0y) | n/a | n/a | **fixed**: a maturity not a whole number of coupon periods (within 1e-9 periods) now raises `ValueError` (stubs/accrued interest not modelled); `tests/test_fixed_income.py` |
| Maturity of half a period or less (`n_periods = 0`) | n/a | n/a | **fixed**: previously raised `ZeroDivisionError`; now a `ValueError` saying no whole coupon period is left (`tests/test_fixed_income.py`) |
| NaN or infinite face value, coupon rate, yield or maturity | n/a | `ValueError` naming the input | **fixed** 2026-12-30: NaN returned a NaN price; an infinite yield raised `ZeroDivisionError` and an infinite maturity `OverflowError` (`tests/test_fixed_income.py`) |
| 1 + y/f ≤ 0 | n/a | `ValueError` naming the yield | **fixed** 2026-12-30: a yield of −500% on a 5-year 5% semiannual bond returned a price of 0.75 and a negative DV01 |
| Price of zero (e.g. zero face value), or a result too large for a float | n/a | `ValueError` | **fixed** 2026-12-30: raised `ZeroDivisionError` or `OverflowError` |
| Invalid frequency (0, negative, non-integer, bool) | n/a | n/a | **fixed**: `frequency` must be a positive integer, else `ValueError` naming it (`tests/test_fixed_income.py`) |

## Day counts and compounding (`core/daycount.py`)

Added 2026-12-10. Tests: `tests/reference/test_daycount_reference.py`; running it as a script prints
the figures below (seed 20261210).

Conventions: dates are `datetime.date` (no time of day, no business-day adjustment); a year fraction is
negative when the end precedes the start, as in QuantLib. Seven day counts, with QuantLib 1.44's rules
(`ql/time/daycounters/thirty360.cpp`, `actualactual.cpp`): ACT/360, ACT/365F, ACT/ACT ISDA, 30/360 Bond
Basis (QuantLib `BondBasis`, not ISDA's 30E/360), 30/360 US (QuantLib `USA`, with its end-of-February
rules), 30E/360 (Eurobond Basis) and 30E/360 ISDA (needs the termination date, which QuantLib defaults to
none). Rates are decimals and times are years. Compounding is simple (1 + r t), compounded f times a
year ((1 + r/f)^(f t)) or continuous (exp(r t)); conversions go through the log of the compound factor
(log1p, expm1).

| Check | Reference | Tolerance achieved | Status |
| :--- | :--- | :--- | :--- |
| Day count and year fraction, 7 conventions × 60,401 date pairs: every pair of 201 dates (the 1st, 15th and 28th to 31st of each month of 2023 to 2025, and the end of February 2000 and 2100), both orders, plus 20,000 random pairs from 1990 to 2060, half of them at month ends | QuantLib 1.44 `dayCount` and `yearFraction` | 0 differences in day count; year fractions identical (0 abs) | pass |
| Each 30/360 rule on its own case: a 31st start and end (Bond Basis 60, 62 when the start is the 29th; 30E/360 61), the last of February (US 30, 360, 44), the termination-date exception of 30E/360 ISDA (358 at termination, 360 otherwise) | QuantLib 1.44 `thirty360.cpp`, hand-computed | exact | pass |
| ACT/ACT ISDA across a year end: 184/365 + 182/366 from 1 July 2023 to 1 July 2024; reversed dates give minus that | QuantLib 1.44 `actualactual.cpp` | 0 abs | pass |
| Compound factor, 2,000 random (rate, t) with rate −5% to 30% and t 0.01 to 50 years, simple, continuous and compounded 1, 2, 4, 12, 52 and 365 times a year | the same formula with Python `decimal` at 60 digits | 2.9e-15 rel (QuantLib's `compoundFactor`: 2.0e-12, from raising a rounded 1 + r/f to the power f t) | pass |
| Equivalent rate, the same cases, every pair of the 8 rate kinds (128,000 conversions) | `decimal` at 60 digits; QuantLib `InterestRate.equivalentRate` | 3.0e-15 rel (worst: weekly to simple over 48 years); QuantLib's own error reaches 2.0e-10 rel (a 0.019% simple rate converted to daily compounding, where c^(1/(f t)) − 1 cancels), so the two differ by at most 2.0e-10 rel | pass |
| Round trip A → B → A, same conversions | identity | 2.2e-16 abs | pass |
| Hand cases: 5% over 2 years gives 1.1, 1.1025, 1.025⁴ and e^0.1; 5% annual is 2(√1.05 − 1) semiannual and ln 1.05 continuous | the definitions, at 60 digits | 1.7e-16 rel | pass |
| A datetime or string as a date; unknown convention; missing or misplaced termination date; NaN or infinite rate or time; negative time; zero time for a conversion; frequency not a positive whole number, or given for a simple or continuous rate; 1 + r t ≤ 0 or 1 + r/f ≤ 0; factor ≤ 0 | n/a | `TypeError` or `ValueError` naming the input | pass |

**Open.** ACT/ACT ICMA (needs a coupon schedule), business-day calendars and the 30/360 NASD and Italian
variants are not implemented. `analyze_bond` does not use these functions yet: it values on coupon dates
(see above). Not exposed as MCP tools yet (TODO.md).

## `fit_nelson_siegel`

Conventions: maturities in years; zero-coupon yields as decimals; `lambda_decay` is τ in years
(QuantLib κ = 1/τ); unweighted least squares with bounds β0 ∈ [−0.1, 0.5], β1, β2 ∈ [−0.2, 0.2],
τ ∈ [0.1, 10].

| Check | Reference | Tolerance achieved | Status |
| :--- | :--- | :--- | :--- |
| Model curve at fixed parameters equals QuantLib zero rates (4 curve shapes, 8 maturities) | QuantLib `NelsonSiegelFitting` via `FittedBondDiscountCurve`, continuous compounding; Nelson & Siegel (1987) eq. (2) | 1.2e-15 abs | pass |
| Recover (β0, β1, β2, τ) from noise-free QuantLib curves (upward, inverted, humped, dip; 10 maturities 3m to 30y) | QuantLib-generated data | β0 7.1e-10, β1 1.2e-9, β2 9.8e-9 abs; τ 4.7e-7 rel; R² ≥ 1 − 2.2e-15 | pass |
| Limits y(0+) = β0 + β1, y(∞) = β0 | Nelson & Siegel (1987) | 1.5e-8 abs at m = 1e-9 (engine floors m/τ at 1e-6); 2.0e-7 abs at m = 1e5 | pass |
| Curvature loading peak with Diebold-Li λ = 0.0609/month | Diebold & Li (2006), §2.1: peak at ~30 months | peak measured at 29.45 months | pass |
| Fit with 2bp Gaussian noise (seed 7); same data in reverse order | property | R² = 0.99943; β0 error 9.8e-5; order changes β by ≤ 4.8e-7 | pass |
| Percent inputs (4.5 for 4.5%) | n/a | `ValueError` explains how to pass decimal yields | pass |
| Starting long rate y[−1] outside [−0.1, 0.5] or slope y[0] − y[−1] outside [−0.2, 0.2] | fit bounds | `ValueError` names the input, value and allowed range. Endpoints are accepted. | pass |

## `solve_merton_model`

Conventions: E and D in the same units; σ annualised decimal; r continuously compounded; T in
years (debt maturity = default horizon); distance to default = risk-neutral d2; default
probability = N(−d2) = Q(V_T < D); spread = −ln((V − E)/D)/T − r in bps, continuous, floored
at 0.

| Check | Reference | Tolerance achieved | Status |
| :--- | :--- | :--- | :--- |
| Worked example E=3, σE=80%, D=10, r=5%, T=1 → V=12.40, σV=0.2123, d2=1.1408, PD=12.7%, debt=9.40, expected loss 1.2% | Hull, *Options, Futures, and Other Derivatives*, Example 24.3 | engine: V=12.3954, σV=0.212305, d2=1.140826, PD=0.126971, debt=9.3954, EL=1.229%; all within Hull's rounding | pass |
| Equity re-priced as a call on assets, and Δ·σV·V = σE·E (5 cases) | QuantLib `BlackCalculator` | 5.9e-15 rel | pass |
| PD = N(−distance_to_default) | definition | exact (same formula) | pass |
| Deep-distress / long-horizon inputs satisfy both Merton equations (5 cases) | Merton (1974) equations, Hull eqs. 24.3-24.4 | residuals ≤ 7.3e-13 rel | **fixed** (see below) |
| Grid of 1,728 inputs (E 0.1 to 500, σE 5% to 300%, D 1 to 1000, r 0 to 10%, T 0.25 to 10y) | Merton equations | before: 41 cases with residual > 1e-6, worst 0.90; after: 0 failures, worst 3.6e-12 | **fixed** |
| Negligible debt: V → E + D·e^{−rT}, σV → σE·E/V, PD → 0, spread → 0 | limiting case | exact (0 rel); PD 1.6e-264 | pass |
| PD rises with leverage and with equity volatility | property | strict | pass |
| Non-positive E, σE, D or T | n/a | `ValueError` | **fixed**: previously D=0 or T=0 raised `ZeroDivisionError`, and E=0 or σE=0 returned output that looked valid (e.g. E=0 gave PD=1.0, σV=1.8e-12) |
| NaN or infinite input (each of the five) | n/a | `ValueError` naming the input | **fixed** 2026-12-30: r=∞ returned PD=0 as if computed; D=∞ or r=−∞ raised `ZeroDivisionError`; the others raised SciPy's message without naming the input (`tests/test_fixed_income.py`) |
| D·e^{−rT} not a positive finite number (e.g. r=±200, T=5) | n/a | `ValueError` naming the rate and maturity | **fixed** 2026-12-30: overflow raised `OverflowError`; underflow to 0 returned PD=0, as if there were no debt |
| Credit spread, 1,003 firms (E and D 0.1 to 10,000, σE 5% to 300%, r −1% to 12%, T 0.2 to 32y) | the Merton equations solved in 100-digit `decimal` arithmetic (`tests/reference/test_merton_spread_reference.py`) | 5.1e-9 bps absolute; 5.5e-10 relative (spreads above 1e-6 bps) | **fixed** 2026-12-30 (see below) |

**Bug fixed: Merton solver returned non-solutions without warning.** The 2-D `scipy.optimize.root`
(`hybr`) call ignored `sol.success`. For distressed or long-horizon inputs it stopped at points that
do not satisfy the equations, and the engine reported them as results. Example: E=0.1, σE=200%,
D=100, r=3%, T=5:

| | V | σV | d2 | PD | spread (bps) | equity-equation residual |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| before | 0.7806 | 1.0800 | −3.1549 | 0.999197 | 9,680.0 | 10.2% |
| after | 0.2149 | 1.6303 | −3.4667 | 0.999737 | 13,238.2 | 0 |

For E=0.1, σE=300%, D=100, r=3%, T=10 the old solver returned V=5.366, σV=0.416 (residual 90%);
the correct root is V=0.10000, σV=2.99994. The engine now reduces the system to one equation in
σV, with V solved from the equity equation inside (E, E + D·e^{−rT}]. That equation always changes
sign on [σE·E/(E + D·e^{−rT}), σE], so Brent's method on that bracket converges. The engine then
checks both residuals (relative 1e-8) and raises `ValueError` if either fails. In-repo inputs
(examples, benchmark case, tests) give the same V, σV, d2, PD and spread to 6 decimal places
before and after, so no quoted numbers changed.

**Bug fixed (2026-12-30): the credit spread when default is almost certain.** The debt value was computed as
V − E, two nearly equal numbers when equity is worth almost as much as the assets. On 20,000 random firms from the
ranges above the spread was off by more than 1 bp on 81, and returned as 0 on 30 of them; every one had a default
probability above 0.99999999. Example: E=263.63, σE=298%, D=2.36, r=7.07%, T=29.75y gave 0 where the model's spread
is 10,763 bps. The engine now uses V·N(−d1) + D·e^{−rT}·N(d2), the same quantity without the subtraction, in
logarithms. V, σV, d2 and PD are unchanged, and for σE up to 100% spreads moved by less than 1e-7 bps.

**Open.** The spread uses the model's debt value V − E, which is consistent with the model but is not
a market spread. Multiple roots were not found on the 1,728-case grid (200-point σV scan); this is
not a proof of uniqueness.
