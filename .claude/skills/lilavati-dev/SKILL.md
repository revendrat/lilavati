---
name: lilavati-dev
description: Coding, testing and documentation rules for Project Līlāvatī (lilavati-finance). Use whenever writing or reviewing code, tests, docs, papers or benchmark material in this repository, especially numeric finance code (pricing, risk, econometrics, accounting checks), MCP servers, LLM clients, or any change that states a number or capability in docs.
---

# Līlāvatī developer skill

Līlāvatī is an alpha toolkit: deterministic finance engines exposed as FastMCP tools, Z3 accounting
checks, provenance and point-in-time data, and a benchmark. Credibility depends on every number being
right and every claim being true. These rules come from real bugs found in this repo; follow them.

## 1. Workflow (every change)

1. Read the code you are changing and its tests before editing. Re-verify any claim in a task
   description yourself (grep, run it); task notes and reports can be wrong.
2. For a bug: write a test that fails on the current code, then fix, then show it passes.
3. Run and paste the tails in your final message:
   ```bash
   uv run ruff check src tests scripts examples
   uv run mypy src
   uv run pytest
   ```
   If you touched docs: `uv run --extra docs --extra dev mkdocs build --strict`.
   If you touched docs, docstrings or printed text: `uv run python scripts/check_claims.py`.
   If you touched a tutorial or an API a tutorial uses: `uv run python scripts/check_tutorials.py`.
   Or all at once: `uv run python scripts/check_all.py` (`--fast` skips the docs build and tutorials).
   CI (`.github/workflows/ci.yml`) runs all of these plus every example and the manifest check.
   If you touched an engine used by examples: run the affected `examples/*.py`.
4. Grep docs, papers, tutorials and examples for numbers your change affects; refresh them by
   re-running code. Never edit a quoted number by hand-calculation.
5. Do not commit, push, tag, publish or change GitHub settings unless the maintainer asks. A "go" on
   the day's goal card (`lilavati-daily` skill) approves the commit, push, pull request and merge for
   that goal once every check and CI pass; nothing outside the card. Other people's pull requests
   are reviewed and, when they pass, merged as part of the daily routine (`lilavati-daily` section 1b,
   including when to stop and ask). Conventional Commits; one logical change per commit.
6. When testing old code against a new test, note that `pyproject.toml` sets
   `pythonpath = ["src"]`, which overrides `PYTHONPATH`: run the old copy with its own config
   (`pytest -c`, `--rootdir`) and confirm which module loaded via `module.__file__`.
7. When delegating to another agent, give it an explicit file list it may touch, forbid git writes,
   and independently verify its key claims (run old vs new code) before reporting them as fact.

## 2. Numeric code rules

- **Zero LLM arithmetic.** Every computed number comes from deterministic code (NumPy, SciPy,
  statsmodels, arch, cvxpy, DuckDB, Z3), exposed as an MCP tool where useful. LLMs extract
  parameters and dispatch tools.
- **Test against independent references, never against the implementation.** Use a textbook
  worked example (Hull, Fabozzi, López de Prado, Tsay), the original paper, or a mature library.
  QuantLib 1.44 is a test-only dev dependency; reference tests go in `tests/reference/` with the
  source cited next to each expected value. Add property tests (parity, monotonicity, limiting
  cases, finite-difference Greeks) where references are thin.
- **State units and conventions in the docstring**: annual vs per-period, compounding/frequency,
  day-count, percent vs decimal (prefer decimals), vega per vol point vs per 1.0, theta per day vs
  per year, price units vs fractional vol. Inconsistent units caused the Almgren-Chriss bug
  (fractional vol used where price-unit vol was required).
- **Check solver output.** A root-finder or optimiser result must be validated (residual check)
  before returning it; raise instead of returning a non-solution. The Merton solver silently
  returned points with 10–90% equation error because convergence was never checked. For CVXPY,
  check `problem.status == cp.OPTIMAL`: Black-Litterman returned equal weights when the solve failed.
  Name the solver (`solver=cp.CLARABEL`): left to choose, CVXPY picks among whatever is installed.
  Where an equation can have several roots, do not return whichever one the search meets: XIRR on cash
  flows that change sign twice has two rates (10% and 20% for −100, 230, −132), and a spreadsheet iterating
  from a guess reports one. Prove uniqueness where a rule gives it (Descartes' rule of signs), otherwise
  scan, and raise naming every root found unless the caller brackets one (`core/corporate_finance.py`).
- **Cite the libraries you rely on** in `docs/validation/libraries.md` (method, check, licence, citation
  confirmed against the publisher or the project's citing page; versions from `uv.lock`).
- **Never return a placeholder that looks computed.** If a search or solver finds nothing, raise.
  Do not fill result fields with defaults: the fractional-d search returned `optimal_d=1.0,
  adf_p_value=1.0` and the undifferenced input as if they were results.
  A neutral fallback inside a score counts: the Beneish M-score set GMI, AQI, DEPI and LVGI to 1.0 when
  undefined and said nothing; it now names them (`neutralised_indices`) next to the score.
- **A limit or failure must not look like success.** When a loop stops at a limit, report it
  (`AgentOutput.completed = False`). `max_reflection_iterations` once also capped tool rounds,
  so a 3-step tool plan returned an empty answer with `smt_invariants_verified=True`.
- **No fabricated fallbacks in agents or connectors.** `FinancialSearchAgent` returned Apple's
  figures with invented page numbers for any symbol when SEC was unreachable, and the research agent a
  fixed target price; both looked like results. On missing data return nothing and say why (`notes`),
  or label an illustrative baseline and list every assumed input. A citation field with no real
  value is `None`, not a placeholder (`page=1` for XBRL facts, a hash of an identifier string).
- **A check must not use a value derived from what it checks.** The three-statement model back-solved
  opening cash from the cash flows, so its cash reconciliation always held, and set
  `cash_reconciled=True` anyway; deriving liabilities as assets minus equity makes A = L + E hold by
  construction. Take each input from the source (the prior-period comparative in the same filing),
  run identity checks on reported numbers only, and record every derived field with its formula.
  Test that the check fails on a perturbed input. The 10-K PDF parser and the Ind AS crosswalk had
  the same hard-coded `cash_reconciled=True`, plus equity substituted by assets minus liabilities;
  the investment committee checked 100 + flows against 100 + flows and passed a balance sheet off by
  595,000. The statement graph added the balance-sheet gap to equity (an opening cash of 1e9 "balanced"
  with a plug of 999,999,974), which also hid that its operating cash flow left out the working-capital
  changes it reported. Grep for checks fed by their own derivation before trusting a `True`.
- **A cutoff belongs to its case.** The benchmark's TPI checked every fact against the latest cutoff of all
  cases, so a fact filed after its own case's cutoff passed. When a check aggregates cases, carry each item's
  own limit with it, and test an item that fails its own limit but passes another case's.
- **Copy an object's whole state, not a re-listed subset of its arguments.** The scenario tree rebuilt
  each branch from eleven named constructor arguments and dropped receivable and payable days, so every
  branch silently used the defaults (45 and 30). Clone with a method that carries every field
  (`StatementGraph.with_drivers`) and test that a non-default field survives the copy. A store is a copy too:
  the bi-temporal store kept a value but not its scale, so 100 in millions came back as 100.
- **A subtotal made of several lines is their sum, not the first line found.** The Ind AS map took
  "first key present" for cost of goods sold (Schedule III shows materials consumed, purchases of
  stock-in-trade and change in inventories) and for tax (current only, no deferred). Map each
  component, sum the ones present, and record the formula.
- **A content hash identifies content, not meaning.** An XBRL fact record has no concept name, so
  Apple's cash with and without restricted cash are identical records with one hash; a store keyed by
  hash alone kept only one concept. Keep every entry under a hash and match on the citation's tag.
  Value tolerances for source amounts are float rounding only: a relative 1e-9 let $479 through on
  a revenue of $478.8 billion.
- **No silent clipping or fallbacks** that change the answer (e.g. clipping both numerator and
  denominator of a sinh ratio). Use numerically stable forms (`expm1`, `log1p`, exp-ratio forms).
- **Do not subtract nearly equal numbers when an identity avoids it.** Merton's debt value as V − E rounded to 0 for
  firms almost sure to default, and a guard turned that into a spread of 0 instead of 10,763 bps. V·N(−d1) +
  D·e^{−rT}·N(d2) is the same quantity with no subtraction. A fallback for "should not happen" (`if x > 0 else
  0.0`) hides such cases: fuzz until it is reached.
- **Thresholds and ratios: compare with a tolerance.** A value exactly at a limit must pass:
  `2.1 / 0.7` is `3.0000000000000004`; `(3 - 2.7) / 3` is `0.09999999999999994`. Compare on the
  level (e.g. emissions ≤ baseline·(1 − target)) or with a small relative tolerance, and test the
  exact-boundary case. This includes barrier touches in path labelling: `100 * 1.1` is
  `110.00000000000001`, so an exact +10% move was labelled "not touched". Score cut-offs too: a Beneish
  M of exactly −1.78 (computed −1.7799999999999998) was flagged and an Altman Z of 1.81 classed distress.
  Find a boundary case by solving for inputs whose exact (Fraction) value equals the limit while the
  float result crosses it (`tests/test_beneish.py`, `tests/reference/test_forensics_reference.py`).
- **NaN passes every comparison check.** `nan > -1.78` is false, so a NaN Beneish input reported "LOW
  RISK"; `revenue <= 0` is false for NaN, so a NaN revenue returned a carbon-stress result. Check
  `math.isfinite` on every input first, then signs, and name the input in the error. Check derived quantities too: a finite rate can
  still make exp(−rT) overflow, or underflow to 0 and price a firm as if it had no debt (Merton, PD 0). A tolerance can be NaN too: the causality check's rtol × max(|a|, |b|) was NaN when one side was
  NaN, so a value that appeared only with future data passed; use `np.fmax` (ignores NaN) and test it.
- **An undefined ratio is `None`, not 0.0 or infinity.** The carbon stress reported a 0.0 EBIT decline for
  zero EBIT (while the cost took it below zero) and an infinite coverage for zero interest (JSON cannot
  carry it; the MCP layer sent null while Python returned inf).
- **Build search grids from integer multiples** (`k * step`), never `np.arange` with a float step:
  `np.arange(0.3, 1.3, 0.3)` includes 1.2 and skips the documented end point 1.0. Do not round
  results to fewer decimals than the step has (0.5625 was reported as 0.562).
- **Use raw statistics, not a callee's built-in verdict.** Combining `is_stationary` (fixed 5%)
  with the caller's `target_p_value=0.10` silently ignored the caller's threshold.
- **Validate inputs at the boundary**: non-finite (NaN/inf), non-positive where undefined,
  zero denominators, empty arrays, invalid probabilities (e.g. CRR up-probability outside [0, 1]).
  Raise `ValueError` with a clear message; never let Z3 "parser error" or `ZeroDivisionError` leak.
- **Order and shape independence**: sort inputs that the maths assumes sorted (strikes), check
  equal lengths, reject duplicates where they break formulas.
- **Map library argument conventions explicitly** and test an asymmetric case. `arch_model(p, q)`
  uses p for the ARCH order, the opposite of Bollerslev's GARCH(p, q); passing them through and
  reading results with `.get(name, 0.0)` made GARCH(1,2) silently return α₂ = 0. Read results by
  key without defaults so a mismatch raises.
- **Pass a library's small-sample convention explicitly and say which one it is.** statsmodels' HAC standard errors
  leave out the n / (n − k) factor by default and Stata's `newey` includes it (0.0667 against 0.0691 on Stata's
  30-observation example); neither is a bug, but an unstated one looks like an error.
- **Test for a singular case directly, not by its symptoms.** A leverage of 1 is computed as 1 − 1e-16, so HC3's
  0/0 came out as a finite number and an `isfinite` check passed it. Check 1 − h against a tolerance. The same
  zero residual made HC1 reject "no timing" in 43% of samples with a single down month (Henriksson-Merton).
- **Use the exact formula, not a shortcut**, and test derived quantities on a simulated process
  where they differ: OU half-life is −ln2/ln φ, not ln2/(1−φ) (27% high at φ = e^−0.5).
- **Use published coefficients exactly** and cite them (the Beneish TATA/LVGI coefficients were
  wrong, including a sign). A test should pin the constant (e.g. all indices = 1 ⇒ known value).
- **A published worked example is a reference to recompute, not to match.** The OTS handbook's DSCR example
  prints 1.19 for 624,600 / 528,606 (1.1816) and prices a rate reset as 30 new years on the original
  principal. Reproduce every printed figure; where one disagrees, show the exact arithmetic, record it as the
  source's slip or simplification on the validation page, and never tune the engine to match it. CPA
  Ireland's variance article computes a 54,000 market size variance and its conclusion calls it 10,000.
  A printed formula can be the slip: Henriksson and Merton's variance (10b) has n₁ for n; read literally it
  reproduces none of their own normal-approximation table, so let the paper's tables decide between readings.
- **Exact arithmetic belongs in the reference test unless the input size is bounded.** The market-timing test
  first summed hypergeometric tails in exact integers; on a 400,000-period sample C(400000, 200000) has about
  120,000 digits and the test ran for minutes. The engine uses SciPy's distribution (log space); the test sums
  the tails exactly on moderate sizes; where the engine must be exact (a critical value at a boundary), cap the
  size and say so in the error (`MAX_EXACT_OBS`). The same holds for exact HC2/HC3 references: keep them small.
- **Assert the reason, not just the outcome.** `assert "REJECTED" in result.pm_decision` passed for a
  firm meant to show manipulation, but it was rejected because its cash flow statement did not
  reconcile. Assert the specific verdict (`startswith("REJECT: manipulation")`) and the inputs'
  consistency, so a test cannot pass for the wrong reason.
- **No invented inputs in examples.** Proxies such as retained earnings = 0.5 × equity, a fixed 70/30
  Scope 1/2 split, or unsourced "~350k tCO2e" for a real company produce plausible numbers that mean
  nothing. Use reported figures, or label inputs as illustrative where they are printed and quoted.
  Never put a real company's name on synthetic data.
- **A summary says what it covers.** The scenario tree's "probability-weighted" net income left out a
  pruned branch with its probability, so a tree whose worst branch ran out of cash reported −3.0 where
  every branch together gives −23.15; it accepted probabilities summing to 1.8 and reported 0.0 when no
  branch balanced (fixed 2026-11-30, found by Tutorial 11). Validate weights (sum to one within a float
  tolerance: `0.6 + 0.3 + 0.1` is `0.9999999999999999`); a flag such as "pruned" is not a filter on an
  expected value; report what was flagged next to the figure (`pruned_probability`); `None`, not 0.0,
  when the inputs to a summary cannot be trusted.
- **Validate what a model hands over at the tool, not in the caller.** Scenario JSON from a model is
  checked by `DeepFinancialAgent` itself (keys, finite values, unique names, probabilities); an empty list
  is an error, not a request for the defaults (`if not scenarios` once swapped `[]` for the defaults).
- **Implement the paper's general case, not a special case under its name.** The order-flow imbalance was
  Cont-Kukanov-Stoikov's e_n only at unchanged prices (a bid tick-up gave −280 instead of 220); HRP used the
  covariance trace for the paper's inverse-variance cluster variance and d for d̃. When a paper's example
  exists, reproduce it number for number before calling an engine checked.
- **Regenerate a paper's example with its own code, its language version included.** López de Prado's HRP
  example is Python 2: `random.randint(0, 4)` drew `int(random() * 5)`, and Python 3's `randint` gives other
  values for the same seed. Write the old draw out, and confirm the regeneration on a printed by-product
  (condition number, the IVP column) before comparing the result.
- **A library is a cross-check only where it follows the paper.** PyPortfolioOpt clusters HRP on d, not the
  paper's d̃, so it cannot confirm that step; say which steps a cross-check covers.
- **Symmetrise matrices before SciPy distance code.** `np.corrcoef` is symmetric only to rounding and
  `squareform` rejected it: HRP raised on the paper's own data. Derive, symmetrise, then set the diagonal.
- **Required inputs over magic defaults** when a default would silently mean the wrong units
  (e.g. `arrival_price` is keyword-only and required).

## 3. Z3 and "verification" language

In the `verify_*` checks every Z3 variable is bound to a concrete input, so `SAT` equals exact rational
arithmetic on the decimal inputs: it verifies the given numbers. `verify_debt_covenant` is plain
arithmetic. Three functions go further and must be described as such, no more:
`diagnose_identities` (smallest sets of figures that explain failed identities, MaxSMT),
`minimum_debt_repayment` (exact optimum under a stated model) and `check_covenants_over_ranges`
(no breach for any input in the given box). Point checks do not need an SMT solver; put Z3 on
questions about sets of values. Inputs are read as exact decimals: `100/3` entered as a float is not
one third, so a limit built from it is not met exactly.
- **Keep solver optima exact until reported.** An optimum usually sits exactly at a constraint; a float
  conversion before re-checking pushed a covenant repayment over its limit by 1e-15 and the solver
  rejected its own answer. Pass `Fraction`s internally; round a reported value in the safe direction.
- **One fresh `z3.Context()` per call** for anything non-trivial: heuristics depend on term creation
  order, so the same covenant-path problem took 9 s alone and 53 s after other Z3 work in the process.
- **Do not show a model the answer a check implies.** A re-read request names the failed checks and the
  figures; it does not say "should be 404,548", which a model can copy instead of reading the source
  (`FilingExtractionAgent`, `show_implied_values=False`).
- **Prompts may name only registered tools.** The role prompts named three tools that did not exist;
  `tests/test_mcp_registry.py` now checks every tool a prompt names.
- **Quote checks ignore whitespace.** HTML-to-text gives "(139,500 )" (a space between table cells);
  gpt-oss-120b quoted "(139,500)" and a spacing-sensitive check sent three correct Microsoft figures
  back for a re-read. `SourceStore` compares snippets with whitespace removed; the characters must match.
- **An unread optional figure is not a zero.** The cash roll-forward without the exchange-rate line
  failed by Microsoft's 196 on true values. In the extraction agent the identity waits for
  `fx_effect_on_cash` unless the caller says the statement has no such line (`fx_line_absent=True`).
- **Combine variances from centred moments, not sums of squares.** PBO's half-sample Sharpe ratios
  built from Σx and Σx² gave a constant trial a variance of 1e-19 instead of 0, which passed the
  zero-variance check; per-block means and centred sums of squares combine exactly.
- **A statistic that needs a count of independent trials says so.** The DSR's threshold is the
  maximum of N independent trials; 400 mirrored and overlapping rules counted as 400 failed a planted
  real effect (Tutorial 09). Put the caveat in the docstring and the tool description.
- **Corners are not ranges.** Check a property over a range with a solver unless monotonicity is shown;
  a leverage-based cash sweep made a mid-range EBITDA the worst case while all four corners complied.
Describe this accurately; never write "proven", "formally guaranteed", "audited" or
"zero hallucination" about this behaviour.

## 4. Docs, papers and claims

- Every number in README, docs, papers or changelog must come from code run in the session (cite
  the script) or a primary source. If you cannot measure it, say so; never estimate or invent
  results, latencies, scores or citations.
- The README capability table marks each feature ✅ implemented / 🟡 partial / 🗺️ planned. Do
  not advertise planned work as done; keep README, `docs/`, `ROADMAP.md` and this skill consistent.
- **Verify every reference against a primary source** (publisher, ACL Anthology, DBLP, NeurIPS/ICLR proceedings, RePEc).
  The papers carried a non-existent "FinBench" (arXiv:2311.12345, a placeholder id), a citation to a fictional
  "Līlāvatī Benchmark Consortium", wrong years (Toolformer, ReAct) and a wrong author list (TAT-QA). Never cite a
  source you have not looked up; if a detail (e.g. page range) cannot be confirmed, give the DOI instead.
- **A source we cannot read goes on the hand-download list.** Paywalls, captchas and bot protection are not
  worked around, and unofficial copies are not used: record the source, where it is and what it unblocks in
  TODO.md ("Papers and files to download by hand"), mark the item `*Blocked*`, and use the file only once the
  maintainer puts it in `data/raw/`. An official open scan is fine (Henriksson and Merton 1981 from MIT
  Libraries' Internet Archive copy, when MIT DSpace showed a captcha).
- **Totals quoted from a table must be recomputed from the results file**, not carried over from an
  earlier run: the SEC pilot was quoted as "64 of 64" in four places while its table and
  `results/connectors/sec_filings_pilot.json` said 71 of 71. A page that says it is "generated" or
  "checked" needs a test that does so (`tests/test_mcp_registry.py` compares the MCP tool table
  in `docs/mcp-setup.md` with the registered tools).
- Record audit results in `docs/validation/<engine>.md` (check, reference, measured tolerance,
  status pass / fixed / open) and update `docs/validation/index.md`.
- **Without a published worked example, compare with the definition in exact arithmetic.** Write the
  formula again in the test with `fractions.Fraction` on the exact binary value of each float input (so the
  error measured is the engine's rounding alone), run seeded random cases of realistic size, compare
  verdicts too, and give the test file a `__main__` that prints the worst errors the page quotes
  (`tests/reference/test_sustainability_reference.py`). Scale errors by the operands where the inputs
  cancel (EBIT − cost near zero), and by the size of what is summed, not by the inputs: at a rate of −49%
  XNPV's discounted flows are 1e7 times its inputs, so an error scaled by the inputs looked like 1e-8. Check the test fails on a mutated engine (an old coefficient). This
  found a cancellation: (EBIT − (EBIT − cost)) / |EBIT| had 4.3e-13 relative error, cost / |EBIT| 2.9e-16.
- Benchmark results: report provider failures (429/503/timeouts/empty replies) separately from
  wrong answers; include a content-free baseline; publish raw outputs in `results/`.
- Never re-roll model failures. `--resume` once re-ran unparsable answers along with provider errors,
  lifting a score from 0.4417 to 0.4667. Re-run only errors and empty replies; record
  `finish_reason` so truncation is distinguishable from a wrong answer.
- **A test uses the same independent unit as the interval.** Four models answering the same 20 questions
  give 80 pairs, not 80 independent observations: the QRD draft's sign test over the pairs gave p = 0.002
  while its interval was (rightly) clustered by question; one sign per question gives p = 0.30. Repeated
  samples of the same filing are the same case: a bound over 324 readings (1.1%) is 3.4% over the 108
  items read. Name the unit next to every p-value and bound (`scripts/paper_statistics.py`).
- **Results are evidence: publish and never edit them.** `results/**/*.jsonl` are tracked; each run
  script writes `<out>.meta.json` (settings, prompt version, git commit); older runs are described
  in `results/legacy_metadata.json` (`null` when unknown, never a guess);
  `scripts/build_results_manifest.py` writes `results/manifest.json` and
  `tests/test_results_manifest.py` fails if it is stale. Quote numbers from `results/ANALYSIS.md`
  (`scripts/analyse_results.py`). Keep superseded runs, labelled, rather than deleting them.
- **Case ids are labels, content hashes are identity.** `generate_cases(2026, 2)` and `(2026, 4)` both
  produced `GEN-T2-000` with different bonds. Ids now carry seed and size (`GEN-S2026-N4-T2-000`),
  records store `case_hash`, and comparisons pair on the hash (`analysis.paired_difference`).
- **Identities must be platform-independent.** Never hash floats produced by exp/log/erf: their last digits
  differ between math libraries (the v1 case hash differed between macOS and Linux CI). Hash inputs, not
  computed outputs, and pin a known hash in a test so CI on another OS catches drift.
- **Statement parsing: labels, rows, gaps.** Match a label at the start of a line before matching it as a substring
  ("Income before provision for income taxes" contains "provision for income taxes"); take a row's trailing
  amounts across wrapped lines (a par value inside a label became "common equity"); skip section headers ending
  in ":"; sum repeated rows (current and non-current term debt); report items not found
  (`missing_items`) instead of zero-filling them. Check parsers line by line against a real filing.
- **SEC figures: anchor on the filing, not on `fy`.** A 10-K tags its prior-year comparatives with its own fiscal
  year; selecting by `fy` returned Apple's FY2024 revenue as FY2026. Use the submissions index, then the facts
  with that accession, end date and duration (`connectors/sec_filing.py`). Prefer XBRL over text parsing.
- **HTML to text: inline tags join, block tags separate.** Microsoft's 10-K splits "INCOME" across spans; replacing
  every tag with a space hid the heading. Anchor on headings followed by figures, not the contents page.
- **When every model fails the same way, check the answer key.** All four models "missed" Walmart's revenue
  identically; the key used net sales where the prompt asked for total revenue. Fix the key and re-score the
  stored replies; do not re-ask.
- **Fixtures that quote real data must be real.** A test fixture labelled "as extracted from Apple's 10-K" once
  contained an invented line; copy excerpts verbatim from the source or label the data synthetic.
- **External services need real contacts, supplied by the user.** SEC EDGAR requires a contact in the User-Agent;
  never invent one (`admin@lilavati.ai` was) and never use the maintainer's email without asking; read it from
  `LILAVATI_SEC_USER_AGENT`.
- **A score within tolerance does not show the inputs were read right.** On all four generated bond
  cases, semiannual coupons move the price by 0.07% to 0.41%, inside the 0.5% tolerance, so a reply that
  passed `frequency=2` for an annual bond scores as right. Review tool arguments against the case's
  inputs (`bench/review.py`), and pick tolerances that separate the conventions a case tests (benchmark v2).
- **Say when an expectation was written, and whether it was met.** The QRD paper listed carbon intensity among
  the expected errors, then said the errors lay "where expected" although the benchmark had none there; it also
  said both key faults were found because every model failed identically, when one stored reply revealed the
  bond prompt. Date expectations from the git history, report the ones not met, and check a claim about how a
  fault was found against the changelog.
- **Read the prompt before blaming the model.** Prompt v2 defined `bond_price` as "price of the 5-year
  bond" for generated 2-10-year bonds; gpt-oss-120b priced a 10-year bond as 5-year and was scored
  wrong. Bump `llm_eval.PROMPT_VERSION` whenever the model-visible text changes, and never mix versions.
- **Tool-arm results measure dispatch, not engines.** Expected values come from the engines the tools
  call; say so wherever tool-arm accuracy is reported. A provider rejecting a malformed tool call
  (Groq HTTP 400 `tool_use_failed`) is `model_error`, not a provider failure.
- **A tool description states every sign convention and unit a model must supply.** The benchmark's
  `reconcile_cash_flow` said only "opening cash + CFO + CFI + CFF equals closing cash"; Qwen3.8 27B passed
  investing and financing outflows as positive numbers in all four accounting cases, got "does not
  reconcile" and repeated the identical call to the round limit. Read the stored `tool_calls` arguments
  against the case inputs before naming a cause for a tool loop; the vega unit miss had the same root.
- Answer parsers must handle inline reasoning: strip `<think>...</think>` before extracting JSON.
  A greedy first-`{`-to-last-`}` match failed on braces inside `qwen3.6-27b` reasoning. After a
  parser fix, re-score stored replies (`--rescore`) instead of calling the model again.
- **Markdown lists need a blank line before them** (Python-Markdown, unlike GitHub): a list right
  after a paragraph line renders as one run-on paragraph. Do not patch with `<br>`; add the blank
  line. Mermaid diagrams render only through the `mermaid` custom fence in `mkdocs.yml`; use
  `<br/>` for line breaks inside node labels, not `\n`.
- No marketing language ("institutional-grade", "first", "definitive"). The project is alpha.
- **Claims are linted.** `scripts/check_claims.py` fails on proof, guarantee, "audited", maturity and
  priority language in docs, docstrings and printed text unless the line negates it or carries a
  reviewed `claims-ok` marker. Never reword published benchmark case text to satisfy it (that changes
  the case hash): mark it `claims-ok` with the reason.
- **Describe what is tested, not what is planned.** README listed purged cross-validation, tranche
  waterfalls and VWAP as benchmark content; none existed. Feature tables need a "today" and a "planned" column.
- **No third-party scripts without need.** The docs loaded polyfill.io, whose domain served malware after a 2024
  ownership change. Load scripts only from pinned, reputable CDNs, and only when required.
- **Tutorial code is executed.** Titled fences (`python title="file.py"`) build files; untitled blocks
  run against them; `tests/test_*.py` titles run under pytest (`scripts/check_tutorials.py`).
- **Agent first (maintainer direction, 2026-11-29).** What we build should get users started with agent
  workflows: a tutorial or feature opens with the workflow it serves (what the agent is asked, what the model
  proposes, which tool computes, which check gates it), runs its first steps without an API key, and shows
  engine internals after. This changes how work is framed, not what ranks first: correctness and validation
  still come before new agent features (Tutorial 11 opens with the research agent, then the graph under it).
- **Familiar packages for data in tutorials (maintainer direction, 2026-11-30).** Tabulate, chart and
  analyse what Līlāvatī extracts or computes with packages students and analysts already know: pandas
  (or polars) for tables, statsmodels and SciPy for statistics, scikit-learn for machine learning; a
  plotting library and a deep-learning framework once they are agreed as a dependency (TODO.md; ask
  first, since tutorial code runs in CI). The numbers still come from Līlāvatī's engines and checks; the
  familiar package arranges and analyses them, and a tutorial shows the check against its own table
  (Tutorial 11 Step 4 recomputes the tree's expected value from a DataFrame).
- **Every user-facing feature ships with a tutorial** in `docs/tutorials/NN_<topic>.md`, added to the
  `mkdocs.yml` nav and, if relevant, to the course schedule (`docs/course/index.md`). Structure:
  who it is for and time/cost; learning objectives; runnable steps (commands and code you ran);
  "what can go wrong", tied to real failures found in this repo; "Using this with Claude Code"
  (which skill); exercises; notes for instructors. Link measured numbers to `results/ANALYSIS.md`
  or a validation page instead of copying them, so they cannot drift. Run every code block that
  needs no API key before publishing the tutorial.
- **Before rewriting an example, grep `tests/` for importers** (`tests/test_tutorial_agents.py` imports examples 07–09).
- **When an engine's output changes, grep the papers for it.** After the Altman fix the framework paper
  still quoted Apple's Z-score as 12.02 (it is 9.71), and the benchmark paper quoted a content-free
  baseline (15.7%) that no script reproduced (15.0%). Re-derive every number in `docs/papers/` from a
  script before a revision, and keep the script.
- **When you correct a claim, grep tutorials and examples too.** "Z3 proves covenants", an "equity
  cure" that was really debt paydown, and `serve_agent(host="0.0.0.0")` were corrected in the docs and
  code but survived in Tutorial 01 and `examples/06` until 2026-11-22. Search `docs/tutorials/`,
  `examples/` and `docs/index.md` for the retired wording in the same change.
- User-facing workflows also get a skill (`.claude/skills/<name>/SKILL.md`) so AI agents follow
  the same rules as the tutorial (example: `lilavati-bench` for running and analysing benchmarks).
- **Data downloaded by hand stays in `data/raw/`; tests find it by hash.** NSE's terms forbid automated
  collection, so the Maruti filing is git-ignored, its test looks it up by SHA-256 and skips without it,
  and tutorial blocks that read `data/raw/` are skipped in CI and show the output of a local run.
- **A page named "iXBRL" may not be inline XBRL.** NSE's `_iXBRL_WEB.html` is a rendering: labels and
  values, no `ix:` tags. Check the markup before choosing a parser; match labels within their section,
  and use the nearest heading to separate repeated labels ("Total Trade payable", "Interest paid").

## 4b. Keeping docs, tutorials and use cases current (process)

**Every feature, in the same pull request** (a feature is not done until all apply):

1. Docstrings state units, conventions and what is not done.
2. Validation: a section in `docs/validation/<engine>.md` (check, reference, measured result, status),
   a row in `docs/validation/index.md`, and an `Engine` in `lilavati/validation_status.py` (status,
   README row, tools); then `uv run python scripts/render_validation_status.py`.
3. README: the capability row (✅ / 🟡 / 🗺️; "pilot" or "not yet checked against a reference" where the
   status requires it, which a test checks); the use-case row ("Who it's for") of every persona the
   feature serves, with its tutorial; the tutorials table and count.
4. Tutorial: a new `docs/tutorials/NN_<topic>.md` or a new step in an existing one, with the standard
   sections (who and time; learning objectives; where this fits; steps whose output you ran; what can
   go wrong; using this with Claude Code and MCP; exercises; for instructors). List it in
   `mkdocs.yml`, the README table, `docs/index.md` and a week of `docs/course/index.md`, and link it
   from related tutorials' "Where this fits".
5. MCP tools: `docs/mcp-setup.md` and the tool count in `tests/test_mcp_registry.py`.
6. CHANGELOG (Added, Fixed, Docs), the ROADMAP item and the TODO item (what is done, what is open).
7. This skill: a rule for each general lesson, the repository map, a change-log line.
8. Papers: if the feature completes or advances a ROADMAP or TODO item, revise the paper it belongs to
   (section 4c).
9. Checks: ruff, mypy, pytest (including `tests/test_docs_coverage.py`), `mkdocs build --strict`,
   `check_claims.py`, `check_tutorials.py`, `check_papers_current.py`.

**Regular sweep** (in every pull request that changes behaviour, before any release, and at least
monthly):

- Grep `README.md`, `docs/`, `docs/tutorials/`, `examples/` and `docs/papers/` for the changed module and
  for "not implemented", "planned", "not yet" and "open" near it: the change may have made them stale
  (README said "eight tutorials" after the ninth was added).
- Re-run the tutorials and the examples they quote; refresh quoted output from the run, never by hand.
- Read the README use-case table and the course schedule as a newcomer: does each persona's row list
  what exists today, with its status and tutorial?
- Recheck the open items on validation pages and move what is done from TODO to CHANGELOG.
- Keep TODO.md's markers true: an item that waits on the maintainer, reviewers, budget, a key or a
  download carries `*Blocked: <reason>.*`; a deadline carries `*Due: YYYY-MM-DD*`; remove a marker
  when the wait is over. `scripts/next_goal.py` offers only unblocked items.

`tests/test_docs_coverage.py`, `tests/test_validation_status.py` and `tests/test_mcp_registry.py`
enforce the mechanical parts; the sweep is judgement and is part of review.

## 4c. Papers: revise at each milestone

The two working papers (`docs/papers/01_framework_paper.md`, the system; `02_benchmark_paper.md`, the
benchmark) describe the project as it is, so they fall behind whenever a milestone lands. On
2026-11-26 the framework paper still quoted an Altman Z-score from before a fix, described a Johansen
test that does not exist and called a risk-neutral default probability physical.

**When.** Revise the paper a milestone belongs to in the same pull request, or the next one:

- a ROADMAP or TODO item is completed (`[x]`) or advanced (`[~]`) with a date:
  `uv run python scripts/check_papers_current.py` lists the dated items newer than each paper's
  "Version of" line, and suggests which paper each concerns;
- an engine's validation status changes, or a fix changes an output a paper quotes;
- new measured results land in `results/` (benchmark runs, real-filing pilots, evaluations);
- before a release, a tag, or an arXiv or journal submission.

The framework paper covers engines, checks, connectors, agents, case studies and latency; the benchmark
paper covers cases, tracks, metrics, runs, results and error analysis.

**How.**

1. Load the `academic-journal-writing` skill if it is available (the author's style, British English,
   APA citations, the pre-submission checklist); otherwise apply these rules directly.
2. Re-derive every number the revision touches from a script, test or results file, never by hand, and
   name the source. A number no script reproduces is removed or corrected, not kept (the content-free
   baseline was 15.7% in the paper and 15.0% from `scripts/trivial_baseline.py`).
3. Describe what is implemented and measured; mark proposed or unchecked parts as such, with the
   engine's validation status, and update the limitations section.
4. References: add only sources you have read (title, venue, year and DOI checked). Mark anything
   unconfirmed with `<!-- VERIFY: ... -->` and list it for the author; never complete author lists from
   memory.
5. Consistency: counted lists are true counts ("four contributions"); every section, table and figure
   reference resolves and every table is cited; abstract, body and conclusion report the same numbers.
6. Bump the "Version of <day> <Month> <year>" line (the script reads it) and add a CHANGELOG "Docs"
   entry naming what changed.
7. Checks: `check_claims.py` (APA reference entries count as other authors' titles), `mkdocs build
   --strict`, `analyse_results.py --check` when results are quoted, and `check_papers_current.py` showing
   no milestone newer than the version.
8. Readiness for arXiv is the author's call. List what remains (the author's read-through, VERIFY flags,
   the AI-use statement, endorsement, LaTeX or PDF, a pinned release) instead of declaring a paper ready.

## 5. Secrets, network and LLM clients

- **Packaging: check what ships.** Hatch honours `.gitignore` but not `.git/info/exclude`, so a local
  `uv build` put the private `.agents/tasks/` briefs into the sdist. Exclusions live in
  `[tool.hatch.build.targets.sdist]`; list `tar tzf dist/*.tar.gz` before any release. Releases go
  through `.github/workflows/release.yml` (Trusted Publishing, clean-install smoke test), never a
  token on a laptop.

- API keys only from environment variables. Never put a key in a file, test, fixture, log, commit
  or URL query string; send it in a header (`x-goog-api-key`, `x-api-key`, `Authorization`).
  Before committing: `git diff --cached | grep -E "AIza[0-9A-Za-z_-]{30}|sk-[A-Za-z0-9_-]{20}|gsk_[A-Za-z0-9]{20}"`
  must be empty (Gemini, OpenAI/Anthropic, Groq key shapes). If a key is pasted into chat, pass it
  only as an environment variable on the command (`GROQ_API_KEY=... uv run ...`), never write it to
  `.env` or a script, and tell the maintainer to rotate it.
- Error handling must not echo request URLs or headers.
- Respect provider rate limits (bounded `--max-requests`, resumable runs). The client retries
  429/5xx with backoff (`ModelSpec.max_retries`); scripts with their own retry loop set it to 0.
- **Every provider path needs a request/response round-trip test** against the provider's
  documented format (`tests/test_llm_tool_calling.py`, `httpx.MockTransport` via the client's
  `transport=` argument) **and an opt-in live test** (`tests/integration/`, `LILAVATI_LIVE_TESTS=1`).
  Gemini and Anthropic silently dropped `tools` because only the mock LLM was ever exercised.
- **Framework integrations go through MCP, in the framework's own environment if needed.**
  `langchain-mcp-adapters` requires `mcp<2` but fastmcp 4 needs `mcp>=2.3`, so the LangGraph
  example runs with `uv run --no-project --with ...` and starts the servers as subprocesses. Do
  not pin around such conflicts inside the project; check `uv tree --invert --package <pkg>`.
- **Every engine has one validation status** in `src/lilavati/validation_status.py` (reference-checked,
  piloted on real data, rule-based, not reference-checked), and every MCP tool is decorated with
  `@with_validation_status` under `@mcp.tool`. A new tool without an entry fails at import. After
  changing a status, run `scripts/render_validation_status.py`; tests check the docs and README agree.
- **Every MCP tool declares all four hints** (`readOnlyHint`, `destructiveHint`, `idempotentHint`,
  `openWorldHint`) as booleans matching what it does; `openWorldHint` is true only for tools that
  reach the network (the SEC tools). `tests/test_mcp_registry.py` enforces it.
- **Integration examples must prove tool use**: assert the final answer quotes the tool-returned
  numbers (`examples/integrations/_task.py::check_answer`), and report flaky runs honestly.
- **A view and a tool that show the same figure call the same function, by keyword, and a test compares them.** The
  first FINOS Workspace widget passed covenant inputs by position in the wrong order: it said "complies" while the
  linked MCP tool asked for a 45m repayment. Same-typed float arguments never raise when swapped.
- **An integration tested only against a published contract says so everywhere it is listed** (README, docs, example
  docstring): "contract-tested, not run in a deployment". Read the schema's allowed values, not only its examples:
  `authType: "none"` looked right and is not in Workspace's contract.
- Free-tier Gemini endpoints return 503 "high demand" often: use generous backoff
  (ADK: `GenerateContentConfig(http_options=HttpOptions(retry_options=HttpRetryOptions(...)))`).
- Groq (OpenAI-compatible, `GROQ_BASE_URL`): it validates tool-call arguments server side and returns
  HTTP 400 `tool_use_failed` for a malformed call (`qwen3.8-27b` failed the live tool test 2 of 3 runs);
  that is a model failure, not a client bug. Temp 0 is not deterministic there, so report run-to-run spread.
- Gemini: put system prompts in `systemInstruction`, sanitise JSON Schema to its OpenAPI subset
  (no `title`, `default`, `additionalProperties`), and echo `thoughtSignature` on function-call
  parts. Anthropic: roles must alternate, so merge parallel `tool_result` blocks into one user turn.

## 6. Repository map (verify before relying on it)

| Area | Module | Notes |
| :--- | :--- | :--- |
| Provenance / bi-temporal | `core/provenance.py`, `core/temporal.py` | `CitationRef`, `SourcedValue`, `SourceStore` + `ProvenanceGate(store)` (citation resolution), DuckDB as-of queries, `vintages`, `detect_look_ahead` (values used against stored vintages; the store once dropped the scale) |
| Invariants | `core/invariants.py` | Z3 identity checks; covenant arithmetic |
| Journal | `core/journal.py` | entries checked (balanced, known accounts, one side per line), trial balance with abnormal balances, reported trial balance compared; exact decimals; reference: hand-calculated example + exact arithmetic (no published example: OpenStax is CC BY-NC-SA) |
| Statement graph | `core/graph.py` | one-year projection from an opening balance sheet (must balance), no plug; `with_drivers` for scenario copies; checked against an independent double-entry ledger (`tests/reference/test_statement_graph_reference.py`), not a published example; depreciation assumed inside COGS/SG&A |
| Fixed income | `core/fixed_income.py`, `core/daycount.py` | bonds (price, durations, convexity, DV01), Nelson-Siegel, Merton; day counts (QuantLib's rules, 7 conventions) and compounding conversions |
| Derivatives | `core/derivatives.py` | BSM + Greeks, CRR, implied vol, SABR (Hagan 2002), butterfly check |
| Econometrics | `core/econometrics.py` | ADF, Engle-Granger + OU half-life, GARCH(p,q) (audited) |
| Market timing | `core/market_timing.py` | Treynor-Mazuy and Henriksson-Merton regressions (statsmodels OLS, HC1 default) and the nonparametric test (hypergeometric, SciPy; exact critical values up to 5,000 periods); all 27 critical values of Henriksson-Merton (1981) Tables II.1-II.3; Treynor-Mazuy (1966) not read |
| Regression | `core/regression.py` | OLS with HC0-HC3 and Newey-West errors (`fit_ols`, shared with market timing) and diagnostics; Stata's stored results (macro data) and manual examples (`data/raw/stata/`, by hash, skipped without) |
| Financial ML | `core/financial_ml.py`, `core/backtest_overfitting.py`, `core/backtest_timing.py` | fractional differencing, d* search, triple barrier (audited); DSR, PSR, PBO (reference-checked); purged K-fold and CPCV (tested against definitions only); walk-forward splits (equal to scikit-learn's TimeSeriesSplit for one-bar labels), signal causality check, lagged returns |
| Execution / portfolio | `core/execution.py` | LOB snapshot (Cont-Kukanov-Stoikov OFI, weighted mid), Almgren-Chriss, Black-Litterman (Idzorek 2004), HRP (López de Prado 2016 Exhibit 7): all reference-checked; reference tests in `tests/reference/test_portfolio_reference.py`, `test_order_book_reference.py`; PyPortfolioOpt test-only |
| Market risk | `core/risk.py` | historical, normal, lognormal and Monte Carlo VaR and ES; Monte Carlo options (antithetic, control variate) against Black-Scholes; Basel 1996 traffic light against its Tables 1 and 2 |
| Corporate finance | `core/corporate_finance.py` | loan payments, DSCR (exact minimum), debt yield, LLCR against the OTS 2009 worked example and exact schedules; XNPV and XIRR on dated cash flows (Actual/365 Fixed by default, as Excel), bracketed Brent search with a residual check, Descartes' rule for uniqueness; against Excel's documented examples, 60-digit `decimal` and `np.roots` |
| Sales variances | `core/variances.py` | price, volume, mix, quantity, market share and size in exact rationals (sum with no residue); CPA Ireland (Currie 2024) worked example |
| Sustainability | `core/sustainability.py` | WACI, carbon-tax stress, SLB step-up |
| Forensics | `agents/forensics.py` | Beneish (1999), Altman (1968) |
| Agents | `agents/`, `runtime/`, `framework/` | extraction with repair, research dossier, rule-based committee, search, scenario tree; what each does: `docs/agents.md`; workflows: `docs/agent-workflows.md` |
| MCP servers | `mcp_servers/*_server.py` | 8 servers, `lilavati-mcp-*` scripts, `docs/mcp-setup.md` |
| Filing connectors | `connectors/sec_filing.py`, `connectors/edgar.py`, `connectors/pdf_10k.py`, `connectors/india_filings.py`, `connectors/nse_integrated_filing.py` | filing-anchored XBRL (`extract_filing`, `fetch_filing_extraction`, MCP `get_filing_figures`); `EdgarClient` (contact from `LILAVATI_SEC_USER_AGENT`, `resolve_cik(online=True)`); three-statement model `statement_model_from_filing` (reported / `derived` / `not_reported`, raises on missing required items); Ind AS crosswalk and NSE's Integrated Filing page reader (user-supplied page, pilot on one filing); validation `docs/validation/connectors.md` |
| Workflow | `.claude/skills/lilavati-daily/`, `scripts/next_goal.py`, `scripts/check_all.py`, `scripts/check_papers_current.py` | one goal per day; `*Blocked: <reason>.*` and `*Due: YYYY-MM-DD*` markers in TODO.md (a test checks blocked items are marked) |
| Integrations | `examples/integrations/` | LangGraph, ADK, A2A examples; `--check` verifies answers quote tool outputs; `adk` extra. `finos_workspace.py`: FINOS Workspace backend (widgets and MCP over HTTP), contract-tested only (`tests/test_finos_workspace.py`; Workspace's schema in `data/raw/finos/`, skipped in CI) |
| Benchmark | `bench/` | golden cases, seeded generator (`case_content_hash`, `legacy_case_id`), runner, evaluators. `lilavati-bench run` only runs the reference solver (`--model` is a label). `bench/review.py`: reviews stored replies (faults with evidence, corrected working; T1 and T2 tracks), `scripts/review_replies.py`, Tutorial 12 |
| LLM evaluation | `bench/llm_eval.py`, `bench/tool_eval.py`, `bench/analysis.py` | prompts (`PROMPT_VERSION`), parsing, outcome classes; tool arm with grounding; summaries, bootstrap CIs, paired differences. Scripts: `run_llm_baseline.py`, `run_tool_baseline.py`, `build_results_manifest.py`, `analyse_results.py` |
| Tutorials and course | `docs/tutorials/`, `docs/course/index.md` | one tutorial per user-facing feature; user skill `.claude/skills/lilavati-bench/` |

The PyPI distribution is `lilavati-finance` (the name `lilavati` belongs to another project); the
import name is `lilavati`.

## 7. Keeping this skill current

Update this file in the same change whenever you:
- fix a bug whose cause is a general pattern (add a one-line rule to section 2 or 4 with the
  concrete example),
- add, remove or audit an engine or MCP server (update section 6 and the README table),
- change a workflow command or dependency (update section 1).
Keep rules short and concrete. Remove rules that no longer apply. Add an entry below.

### Change log
- 2026-11-19: Created from the alpha review and engine audit (Beneish coefficients, Almgren-Chriss
  units/clipping, Merton convergence, SABR near-ATM, float boundaries in covenants/SLB, Z3 claims,
  PyPI name collision, benchmark honesty).
- 2026-11-19: Added rules from the financial ML audit (placeholder results, float-step grids,
  barrier-touch tolerance, raw statistics over callee verdicts).
- 2026-11-19: Added rules from the econometrics audit (library argument mapping, exact formulas,
  testing old code under the repo's pytest pythonpath).
- 2026-11-19: Added LLM-client rules after fixing Gemini/Anthropic tool calling (round-trip and live
  tests, provider format notes, retries, limits must not look like success).
- 2026-11-20: Added integration rules (MCP-first framework examples, mcp version conflict, answer
  checks, Gemini 503 backoff) after LangGraph/ADK/A2A examples.
- 2026-11-20: Added Groq presets and `--provider groq`; Groq key-pattern secret check; no re-rolling
  of unparsable answers on `--resume`; `finish_reason` recorded; Groq tool-call/determinism notes.
- 2026-11-20: Inline-reasoning parsing rule and `--rescore` after the `<think>` brace bug.
- 2026-11-20: Repo map notes that `lilavati-bench run` is reference-solver only (docs had implied otherwise).
- 2026-11-21: Tutorial-per-feature rule and user skills; results-as-evidence rules (manifest, meta files,
  no edits); content-hash case identity after the generated-id collision; prompt versioning after the
  '5-year bond' key bug; tool-arm interpretation; Ollama preset needed `/v1`.
- 2026-11-22: Grep tutorials/examples when correcting a claim (Tutorial 01 retrofit).
- 2026-11-22: Claims linter, tutorial-code checker, CI docs/examples/tutorials jobs, docs and release
  workflows; sdist exclude after `.agents/tasks/` was found in a local sdist.
- 2026-11-22: Tutorials 02–04 retrofit: assert the reason, no invented inputs or real names on synthetic data, grep tests before rewriting examples.
- 2026-11-22: Reference-verification rule after the paper reference audit.
- 2026-11-22: Platform-independent case hashes after Linux CI found the v1 hash differed from macOS.
- 2026-11-22: Onboarding docs; tested-vs-planned and third-party-script rules.
- 2026-11-22: 10-K parser live validation rules; real fixtures; user-supplied service contacts.
- 2026-11-23: SEC filing-anchoring, HTML text, and answer-key rules (Tutorial 08).
- 2026-11-23: Added the Markdown list and Mermaid rendering rule (lists on the docs home and
  architecture pages ran together; the architecture diagram showed as code).
- 2026-11-23: Removed the outdated "generic project contact" SEC rule (section 5 now reads the contact
  from `LILAVATI_SEC_USER_AGENT`); added connectors and MCP-table rules after a docs/code sweep found
  a total quoted wrong in four places (64 instead of 71) and an MCP tool table that had drifted.
- 2026-11-23: Added the no-fabricated-fallbacks rule (search and research agents, XBRL citation page
  and hash).
- 2026-11-23: Rule against checks on derived inputs, after the three-statement model back-solved
  opening cash and hard-coded `cash_reconciled=True`; repo map updated for `statement_model_from_filing`.
- 2026-11-23: Subtotal-components rule (Ind AS cost of goods, tax); PDF parser and Ind AS crosswalk
  examples added to the derived-inputs rule; `india_filings.py` in the repo map.
- 2026-11-23: Content-hash rule after building `SourceStore` (identical XBRL records share a hash;
  tolerance for source amounts); repo map lists `SourceStore`.
- 2026-11-23: MCP tool hints rule (test-enforced) after an external scan of an old commit.
- 2026-11-23: Committee example added to the derived-inputs rule (identity checks that could not fail).
- 2026-11-24: Research agent rebuilt on one 10-K (prior year from the same filing's comparatives;
  SG&A summed from its lines when no total is tagged; refuses on missing inputs).
- 2026-11-25: CVXPY status check added to the solver-output rule (Black-Litterman equal-weight fallback).
- 2026-11-25: Validation-status manifest rule (status per engine, returned by every MCP tool).
- 2026-11-25: Rules from the covenant-path work (exact optima, fresh Z3 contexts, corners vs ranges).
- 2026-11-25: Agent rules (no implied values to the model; prompts name only registered tools); repo map row for agents.
- 2026-11-25: Quote checks ignore whitespace; unread optional figures are not zeros (extraction evaluation).
- 2026-11-26: Backtest-overfitting module (DSR, PBO, purged CV); rules on centred moments and trial counts.
- 2026-11-26: Documentation process (section 4b, enforced by `tests/test_docs_coverage.py`); NSE page reader rules (manual downloads found by hash; a rendered "iXBRL" page).
- 2026-11-26: Papers revised; rule to re-derive paper numbers when an engine changes.
- 2026-11-26: Section 4c (revise the papers at each milestone; `scripts/check_papers_current.py`).
- 2026-11-26: `lilavati-daily` skill (one goal per day, approval model A); `next_goal.py`, `check_all.py`; TODO markers.
- 2026-11-27: Pull request review and merge added to the daily routine (`lilavati-daily` section 1b), after
  reviewing #37 (new tests run against `main` and the PR in a scratch worktree; callers checked).
- 2026-11-27: Statement graph without the equity plug; derived-check example and the whole-state copy rule
  (scenario branches dropped receivable and payable days); repo map row.
- 2026-11-29: Agent-first rule for tutorials and features (maintainer direction); summary-coverage rule after
  Tutorial 11 found the scenario tree's weighted figures drop pruned branches.
- 2026-11-30: Scenario tree fixed (expected value over every branch, `pruned_probability`, `None` when a
  branch does not balance, scenarios validated); summary-coverage rule updated, rule on validating model
  output at the tool; familiar-packages rule for tutorials (maintainer direction).
- 2026-12-01: Order book, Black-Litterman and HRP audit (7.3): rules on implementing a paper's general case,
  regenerating a paper's example with its own (Python 2) code, library cross-checks only where they follow the
  paper, symmetrising before SciPy; repo map rows for execution and the statement graph (ledger check).
- 2026-12-04: Community docs must match the repository's settings: CONTRIBUTING.md sent people to GitHub
  Discussions and an `academic-collaboration` label, neither of which existed. Check settings and labels
  (`gh api repos/revendrat/lilavati --jq .has_discussions`, `.../labels`) before naming a channel.
- 2026-12-10: Rule on the independent unit of a test (the QRD draft's pooled sign test counted 80 dependent
  model-question pairs; repeated filing samples counted as separate readings); `check_all.py` runs
  `paper_statistics.py --check`.
- 2026-12-10: Sustainability and forensics re-audit: score cut-offs added to the threshold rule; rules on NaN
  passing comparisons, undefined ratios as `None`, and exact-arithmetic references when no worked example
  exists.
- 2026-12-10: `core/daycount.py` in the repo map. Where a transcendental function is involved, the exact
  reference is `decimal` at 60 digits (it has `exp`, `ln`, `sqrt`); it showed QuantLib's own compounding
  error (2e-10 relative) is larger than ours (3e-15), so a library cross-check states whose error it is.
- 2026-12-11: Rule that tool descriptions state sign conventions (Qwen3.8 27B's cash-reconciliation loops,
  found while revising the QRD paper's section 6.2).
- 2026-12-18: `bench/review.py` in the repo map (answer review, Tutorial 12); rule that a score within
  tolerance does not show inputs were read right (semiannual coupons inside the 0.5% bond tolerance).
- 2026-12-18: `core/journal.py` in the repo map. Check a source's licence before copying a worked example
  into tests: OpenStax's Printing Plus example is CC BY-NC-SA 4.0 and its page excludes AI ingestion, so the
  journal checker uses a hand-calculated example of our own and exact arithmetic instead.
- 2026-12-19: `core/risk.py` in the repo map. A Monte Carlo result is checked by its standard error and by
  the coverage of its intervals (191 of 200 at 95%), not by a fixed tolerance; a regulator's table is read
  from the primary PDF (the Basel 1996 tables), never from memory.
- 2026-12-19: `core/corporate_finance.py` (XNPV, XIRR) in the repo map; the several-roots rule under solver
  output, and error scaled by the size of the discounted terms.
- 2026-12-22: debt service in `core/corporate_finance.py` (repo map); rule that a published worked example is
  recomputed, not matched (two OTS handbook figures are the source's slips).
- 2026-12-22: `core/variances.py` (sales variances) in the repo map; the CPA Ireland slip added to the
  worked-example rule. A tutorial uses its own figures where a source's licence is unclear.
- 2026-12-24: neutral fallbacks inside a score are placeholders too (Beneish `neutralised_indices`).
- 2026-12-25: `core/market_timing.py` in the repo map; a printed formula can be the source's slip (the paper's
  tables decide); exact arithmetic in an engine only for bounded sizes.
- 2026-12-25: a cutoff belongs to its case (benchmark TPI used the latest cutoff of all cases); `detect_look_ahead` and the store's scale fix in the repo map; the copy-whole-state rule applies to stores too.
- 2026-12-25: `core/backtest_timing.py` in the repo map; a NaN tolerance hides a change (causality check).
- 2026-12-25: hand-download list for sources we cannot read; `docs/timing.md` summarises the timing tests.
- 2026-12-29: `core/regression.py` in the repo map; rules on stating a library's small-sample convention and on testing a singular case directly (HC3 at leverage 1). A fixed item's note can survive in `validation_status.py` (Beneish "silently"): grep it when closing an item, since every MCP result carries it.
- 2026-12-30: FINOS Workspace example in the repo map; rules that a view and its tool share one function, and that
  contract-tested is not run; `check_tutorials.py` puts the repository root on the path.
- 2026-12-30: finite-input rule extended to derived quantities (Merton's discounted debt).
- 2026-12-30: cancellation rule (Merton credit spread, checked in 100-digit `decimal`).
- 2026-12-30: benchmark v2 (`bench/v2.py`, `bench/sandbox.py`, `bench/claude_code.py`) and the coverage map
  (`scripts/run_fault_injection.py`). Compare finance tools with plain Python, not only with no tools (they tied on
  Claude Haiku 5.5). A tolerance must be tighter than the convention it tests (v1's microprice tolerance was wider
  than the spread). A number field in an answer form must reject text ("PLACEHOLDER" was accepted and scored wrong).
  Before measuring what a linear check catches, derive it from the check's coefficients.
- 2026-12-30: in a sandbox, packages that are not offered must look absent (`ModuleNotFoundError`), not forbidden:
  installing the docs extra added `charset_normalizer`, and SciPy then failed to import inside `bench/sandbox.py`.
- 2027-01-01: rule on dating expectations and reporting those not met (QRD paper redraft); give the size of a
  miss next to the count when a tolerance is tight (`misses_without_tools`: 5 of 12 within 0.1 per cent).
