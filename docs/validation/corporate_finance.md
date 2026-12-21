# Corporate finance: XNPV, XIRR and debt service (`core/corporate_finance.py`)

Added 2026-12-19. Tests: `tests/reference/test_corporate_finance_reference.py` (18 tests); running it as a
script prints the figures below. Conventions are in the module docstring: cash flows on dates, the first
date the valuation date, time in days over 365 (Actual/365 Fixed, as Excel's XNPV and XIRR) unless another
day count is named, and an annual effective rate.

| Function | Check | Reference | Measured | Status |
| :--- | :--- | :--- | :--- | :--- |
| `xnpv` | Excel's worked example (five flows, 2008 to 2009, at 9%) | Microsoft, "XNPV function": $2,086.65 as printed | 2,086.6476, equal to the cent | pass |
| | 300 seeded random investments, rates −50% to 100% | the definition in 60-digit `decimal` on the exact binary inputs | worst error 3.3e-15 of the sum of the absolute discounted flows | pass |
| `xirr` | Excel's worked example | Microsoft, "XIRR function": 0.373362535, accurate within 0.000001 percent (1e-8) by Excel's statement | 0.37336253351883153; the exact root (60-digit bisection) is 0.37336253351883151…, so the engine is 1.9e-17 from it and Excel's printed value 1.5e-9 | pass |
| | 60 seeded random investments (one to three payments, then one to twelve receipts over up to 30 years) | exact root by bisection in 60-digit `decimal` | worst error 4.5e-16 (relative, or absolute below a rate of 1) | pass |
| | 100 seeded annual cash flows (flows 365 days apart, 2 to 15 years) | ordinary IRR: the positive root of the polynomial, by NumPy's companion-matrix eigenvalues (`np.roots`), a different method | worst difference 1.6e-15 | pass |
| | two sign changes, IRRs of exactly 10% and 20% (−100, 230, −132 a year apart; checked in `Fraction`) | exact roots | raises and names both rates; a bracket returns each to 1e-14 | pass |
| | two sign changes and no IRR (−100, 100, −100) | the quadratic has no real root | raises ("no rate") | pass |
| | a rate above the search range (10,000%) | — | raises; returned with a bracket | pass |
| | a root finder that stops off the root | the residual check | raises | pass |

Uniqueness comes from Descartes' rule of signs, which holds for sums of powers with real exponents: in
x = 1/(1 + r) XNPV is such a sum over the distinct dates, so one sign change in the date-ordered,
same-day-netted flows means exactly one rate above −100%. With more than one sign change the engine scans
rates from −99.9999% to 1,000,000% a year and raises if it finds more than one, rather than return an
arbitrary root as a spreadsheet's iteration from a guess can.

Five deliberate mutations (a 360-day year, the residual check removed, the first of several roots returned,
same-day flows not netted, zero flows counted as positive) each make a test fail.

Not covered: XIRR from a guess (the engine brackets instead), periodic NPV and IRR with a stated frequency,
modified IRR, and rates outside the search range without a bracket.

References: Microsoft, "XNPV function" and "XIRR function", Microsoft Support (support.microsoft.com, read
2026-12-19), the worked examples and the stated 365-day year and XIRR tolerance.

## Loan payments, DSCR, debt yield, breakeven ratio and LLCR

Added 2026-12-22. Tests: `tests/reference/test_debt_service_reference.py` (23 tests); running it as a script
prints the figures below. Conventions are in the module docstring: a nominal annual rate paid
`payments_per_year` times a year (12 by default), DSCR as cash flow available for debt service over debt
service in the same period, and LLCR with a discount rate the caller names.

| Function | Check | Reference | Measured | Status |
| :--- | :--- | :--- | :--- | :--- |
| `level_payment`, `dscr`, `breakeven_ratio` | the worked example: NOI 694,000; 6,300,000 at 7.5%, 30 years | OTS Examination Handbook 210, Appendix A (January 2009): debt service $528,606, DSCR 1.31, breakeven 78.5% | 528,606.17; 1.3129; 0.7846 | pass |
| | the 85% LTV loan of 7,650,000 at 7.5%, and at a 6.5% start rate | the same appendix: $641,879 and 1.08; $580,238 and 1.20 | 641,878.92 and 1.0812; 580,238.45 and 1.1961 | pass |
| | the same loan after a reset to 9.5% two years in | the same appendix: payment $771,904, DSCR "90 percent" | reproduced as 30 years at 9.5% on the original principal (771,904.16; 0.8991); recast on the balance of 7,473,261.51 over the remaining 28 years it is 763,960.14 (0.9084) | pass, source simplification noted |
| | NOI 10% lower (624,600) on the 70% LTV loan | the same appendix prints 1.19 | 1.1816; 624,600 / 528,606 is below 1.185, so the printed 1.19 is a slip in the source | engine right, source wrong |
| `dscr` minimum | a ratio exactly at the minimum (cash flow 0.011, debt service 0.01, minimum 1.1, whose float ratio is 1.0999999999999999) | cash flow ≥ minimum × debt service on the decimal inputs | meets; one cent less does not | pass |
| `debt_yield` | definition | OCC Comptroller's Handbook, Commercial Real Estate Lending, version 2.0 (March 2022), p. 43 | equal | pass |
| `level_payment`, `remaining_balance` | 60 seeded loans (1 to 40 years; 1, 2, 4 or 12 payments a year; 0 to 15%) | an amortisation schedule run payment by payment in exact rationals, ending at exactly zero | worst payment error 2.1e-16 relative; worst balance error 3.8e-16 of the principal, at every payment | pass |
| `llcr` | cash flows equal to k times a loan's own debt service, with and without a reserve | annuity identity: the present value at the loan's rate of its payments is its principal, so LLCR = k (+ reserve / debt) | equal to 1e-13 | pass |
| | 200 seeded cases (1 to 30 years, negative flows included, reserves) | Saudi Central Bank, Guidelines on Management of Problem Loans, Appendix 2 (2020), evaluated in exact rationals | worst error 2.0e-16 of the absolute discounted flows | pass |

Six deliberate mutations (an effective instead of a nominal periodic rate, the balance counted from the wrong
end, LLCR discounting from t = 0, the debt reserve left out, the minimum compared on the float ratio, and a
zero debt service divided) each make a test fail.

The appendix's figures were read from the PDF's text layer. Two of its figures are not reproduced, for the
reasons in the table; a worked example from a supervisor is a reference to recompute, not to match blindly.

Not covered: interest-only periods, balloon payments, sculpted repayment, rate resets inside
`level_payment` (combine `remaining_balance` and a new `level_payment`, as Tutorial 14 does), the project
life coverage ratio, and the choice of discount rate for the LLCR (SAMA's appendix names both the weighted
average cost of debt and the WACC).

References: Office of Thrift Supervision (2009), *Examination Handbook*, section 210, Appendix A, "Financial
Analysis", January 2009; Office of the Comptroller of the Currency (2022), *Comptroller's Handbook:
Commercial Real Estate Lending*, version 2.0, March 2022, p. 43; Saudi Central Bank (2020), *Guidelines on
Management of Problem Loans*, No. 41033343, Appendix 2, "Loan Life Coverage Ratio" (rulebook.sama.gov.sa,
read 2026-12-22).

