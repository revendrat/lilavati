# Līlāvatī to-do: from validated toolkit to verifiable financial intelligence

Working plan from the strategy review of 2026-11-21. The phase summary is in [ROADMAP.md](ROADMAP.md)
(Phases 8–12); this file holds the detail. Every phase ends in a **gate**: measurable evidence that
must exist before the next phase starts, so ambition never runs ahead of proof.

**Mission:** verifiable intelligence for finance. Probabilistic cognition, deterministic computation,
verifiable evidence, reproducible conclusions. One validated engine shared by learners, practitioners,
researchers and AI engineers.

## Principles adopted from the review

- [ ] Publish the **layered guarantees** table in the README and every release note:

  | Layer | Guarantee |
  | :--- | :--- |
  | Financial calculation | Deterministic for fixed inputs, configuration and pinned dependencies, within stated tolerances |
  | Formal invariants | Checked by Z3 on the given numbers; failed identities diagnosed (candidate figures); two covenants decided over input ranges |
  | Data provenance | Traceable to identified sources (document hash, page, tag) |
  | Point-in-time queries | No observation later than the requested cutoff |
  | Agent execution | Reproducible plan and tool trace |
  | LLM reasoning | Evaluated and calibrated, not guaranteed deterministic |
  | Research conclusion | Evidence-supported, with uncertainty disclosed |

- MCP is the interoperability layer, not the product; Līlāvatī stays a tool layer for LangGraph,
  Google ADK and others, not a competing framework.
- Open code is not open data: every dataset states source, licence, retrieval method, version,
  limitations; where redistribution is not allowed, publish ingestion scripts instead of data.
- Every user-facing feature ships with a tutorial and, for workflows, a skill (see the dev skill).

## Corrections to the brainstorm (decided)

- **Multi-agent protocol as a library, not an orchestrator.** Plan validation against a tool
  registry, typed hand-off contracts and an evidence ledger, used inside LangGraph/ADK.
- **India-first data needs per-source licence checks.** *To verify before any doc states it:*
  redistribution terms of NSE/BSE market data, MCA filings, RBI DBIE, and third-party copyright on
  individual FRED series. Licence-clean starting points to confirm: SEC EDGAR, World Bank, ALFRED.
  Checked 2026-11-26: NSE's website terms of use prohibit systematic or automated data collection
  (scraping, extraction, harvesting) without NSE's written consent, and NSE sells the complete XBRL
  series by subscription; BSE's terms not yet read.
- **Decimal arithmetic only where it matters** (money, accounting identities; Z3 already uses exact
  rationals). Floating-point models (Black-Scholes, GARCH, optimisers) get stated tolerances instead.
- **Replay consistency is defined within a tolerance** on pinned dependencies (solvers can differ in
  the last digits across BLAS builds and platforms).
- **Education/conceptual-competency track deferred** until rubrics and human graders exist.
- **External benchmark facts must be verified before citing** (FinToolBench tool/question counts,
  QuantEval arXiv id, FinanceBench and Finance Agent Benchmark details).
- **Added:** contamination control (private held-out seed; keep it off free tiers that train on
  prompts) and project sustainability (domain reviewers, contributor ladder, funding).

## External review of 2026-11-25: decisions

An outside review (written from the docs site, the README and a file listing, not the code) was
checked against the repository. Adopted items are placed in the phases below; the rest, with reasons:

| Suggestion | Decision |
| :--- | :--- |
| One machine-readable capability and validation manifest rendered into README and docs | **Adopted** (Phase 8): the docs home pillar table shows no validation status while the README table does |
| Validation status returned by every MCP tool | **Adopted** (Phase 8), with our own status levels tied to the validation pages |
| Validation page for execution | **Adopted** (Phase 8): Almgren-Chriss was checked against the paper but has no page |
| Typed quantities (scale, instant or duration, accounting basis, consolidation scope) | **Adopted** into the `VerifiedResult` contract (Phase 9) |
| Provenance of derived outputs (inputs' citations, engine version, checks run) | **Adopted** into the evidence ledger (Phase 9) |
| Z3 beyond point checks: unsat cores fed back to the agent; symbolic covenant cure with `z3.Optimize` | **Adopted** (Phase 9). Point checks on concrete numbers do not need an SMT solver; Z3 earns its place on symbolic questions |
| Purged and combinatorial purged CV with Deflated Sharpe Ratio and probability of backtest overfitting | **Adopted** (Phase 9, with 7.4) |
| Calendar and Durrleman density conditions for volatility surfaces | **Adopted** (Phase 9) |
| Process-level benchmark metrics: tool-output faithfulness, unit traps, injected instructions in filing text, cost and latency | **Adopted** (Phase 9) |
| Counterfactual twins to estimate parametric look-ahead; restatement cases; a post-cutoff split | **Adopted** (Phase 10) |
| US GAAP and Ind AS comparability adjustments (leases, cash-flow classification) | **Adopted** (Phase 10), after checking the standards' text |
| Macro-financial pillar on vintage data | **Adopted** as a staged track after the vintage connectors (Phases 10–11) |
| Static trace viewer for teaching and audit | **Adopted** (Phase 12) |
| Common filing-connector interface across XBRL, HTML and PDF | **Adopted** with roadmap 1.5 |
| Move raw benchmark replies out of Git | **Not adopted**: they are the published evidence (1.1 MB, checked against the manifest in CI); the Zenodo snapshot will archive them as well |
| Merge `runtime/` into `framework/` | **Not adopted**: not a duplicate; `framework.FinancialAgent` wraps `runtime.NeuroSymbolicAgent`. Document the layering instead |
| Move result models into `schemas/` | **Not adopted**: cosmetic; the Pydantic result models exist in each engine module |
| README still says "Five Pillars" | Not found in the README; the real drift is covered by the manifest item |
| PyPI release now | Deferred by the maintainer until reviewer feedback |

## Gap analysis (brainstorm item → what exists → gap)

| Item | Exists | Gap |
| :--- | :--- | :--- |
| `VerifiedResult` contract | `SourcedValue`, `CitationRef`, `InvariantCheckResult`, `AgentOutput.completed` | One result type: value, unit, currency, method and engine version, input hashes, status VERIFIED / UNVERIFIED / FAILED / NOT_APPLICABLE |
| Evidence ledger, replay | Tracer spans; tool-arm records store every tool call and output; results manifest with content hashes | Claim-level ledger; re-executing a recorded trace and comparing within tolerance |
| Typed plans / DAG | `core/graph.py` statement DAG; `FinancialState`, `FinancialStateGraph` | Validate an LLM-proposed plan against an allowlisted tool registry |
| Point-in-time | Bi-temporal DuckDB store; TPI partial | Vintage sources (ALFRED); poisoned-corpus track (roadmap 7.15) |
| Data connectors | SEC EDGAR XBRL, 10-K PDF parser, Ind AS crosswalk, market-data normalisation | Live validation (7.5); FRED/ALFRED, World Bank, RBI connectors |
| Ontology | Ind AS crosswalk | Canonical metric ids mapped across US GAAP, IFRS, Ind AS |
| Benchmark | 7-track harness; generator for 5 tracks; no-tool and tool arms; manifest, CIs, paired tests | Real-document cases, abstention cases, multi-agent track, scale (7.13c) |
| Multi-agent | Adversarial committee; MCP servers; LangGraph/ADK/A2A examples | A measured architecture comparison |
| Academy | Tutorials 01, 05–07 at the standard; draft course; two skills | Tutorials 02–04 retrofit; tutorial code run in CI |
| Numerical precision | Z3 exact rationals for identities; tolerance rules in the dev skill | Written rounding and tolerance policy per engine |
| Model governance | Validation pages for audited engines | Remaining audits; assumption registry; intended use and limitations per engine |

## Phase 8 (about 4 weeks): earn credibility, v0.2

- [~] Finish Phase 7 blocking items (2026-11-22):
    - [x] CI runs the strict docs build, every example, tutorial code, claims linter and manifest check.
    - [x] Claims linter and sweep of README, docs, docstrings and examples (7.8, language part).
    - [x] Release workflow (Trusted Publishing, clean-install smoke test) and docs deploy workflow.
    - [x] GitHub Pages enabled (source: GitHub Actions) and `pypi` environment created, tag-restricted (7.10, 7.11).
    - [ ] Maintainer: register the PyPI trusted publisher (7.10). *Blocked: maintainer action (PyPI deferred).*
    - [x] Author name and ORCID in `pyproject.toml`, `CITATION.cff` and the papers (7.12).
    - [x] Framework paper sections 6–7 traced to scripts; Table 1 venues verified and corrected (7.8).
    - [x] All 27 unique reference entries verified against primary sources; 9 corrected or removed (7.8).
- [x] Tutorials 02–04 retrofitted and executed in CI (7.24, 2026-11-22).
- [x] Paired tool/no-tool runs on four Groq models, recorded in the benchmark paper §5.3 (2026-11-22).
- [x] Units in every MCP tool description (2026-11-24; `tests/test_mcp_registry.py` checks it).
- [ ] Tool prompt t3: re-run the tool arm with 3+ samples on the new descriptions; analyse
      `rejected_output` of malformed calls (vega per vol point caused a double division). *Blocked: needs API
      budget; after reviewer feedback, together with benchmark v2 (Phase 9).*
- [ ] Zenodo DOI for the release (7.13b). *Blocked: maintainer action (Zenodo deferred).*
- [ ] External review: one practitioner, one software reviewer (7.17). *Blocked: waiting for the reviewers contacted on 2026-11-24.*
- [x] One machine-readable validation-status manifest for every engine and MCP tool
      (`lilavati.validation_status`); the docs home pillar table and `docs/validation/status.md` are
      generated from it; tests check README rows agree (2026-11-25, review 2026-11-25).
- [x] Every MCP tool result carries its engine's validation status, open items and page (2026-11-25).
- [x] Validation page for execution: the Almgren-Chriss checks against Almgren and Chriss (2000) and the
      fixes; order book, Black-Litterman and HRP listed as open (#14–#16) (2026-11-25).
- **Gate:** v0.2 tagged; every number in README, docs and papers traceable to `results/manifest.json`
  or a validation page.

## Alpha release gate (v0.2)

Do not tag, publish or announce until every item below is true; then ask the maintainer to confirm.

- [x] Claims linter clean and every remaining number traced (7.8).
- [x] Tutorials 01–07 at the tutorial standard and executed in CI (7.24).
- [x] `results/manifest.json` current; benchmark paper numbers match `results/ANALYSIS.md`.
- [x] Author and ORCID (7.12); Pages enabled (7.11); `pypi` environment (7.10); commits on
      `release/v0.2.0`, PR #1 (2026-11-22).
- [x] PR #1 merged with CI green on `main` (b899560); docs site live.
- [ ] PyPI trusted publisher registered by the maintainer (7.10), then tag `v0.2.0`. *Blocked: maintainer action (PyPI deferred).*
- [x] Release candidate artifacts built and verified locally (2026-11-22, `dist/`, see `dist/VERIFICATION-0.2.0.md`).
- [ ] Maintainer go-ahead for the release. *Blocked: maintainer decision.*

## Public announcement readiness (reviewed 2026-11-22)

**Must do before announcing**
- [x] Install path for early users: `pip install "lilavati-finance @ git+https://github.com/revendrat/lilavati@main"`
      (checked in a clean Python 3.12 environment, 2026-11-23; README and getting-started updated).
- [ ] PyPI release deferred by the maintainer (2026-11-23) until reviewer feedback and the LinkedIn
      announcement are in. Do not push a `v*` tag before the trusted publisher is registered: it
      triggers `release.yml`, whose PyPI upload would fail (7.10, 7.18). *Blocked: deferred by the maintainer.*
- [ ] External review by one practitioner and one software reviewer (7.17), or announce explicitly as
      "alpha, seeking review" and link the known limitations. Reviewer email and LinkedIn drafts written
      2026-11-23 (maintainer sends them). *Blocked: waiting for the reviewers contacted on 2026-11-24.*
- [ ] Announcement text and channels (not drafted yet); link the docs site, getting-started page and
      known limitations. *Blocked: after reviewer feedback (the release announcement).*
- [x] First-contribution tasks opened as GitHub issues (2026-11-23): #6–#13 `good first issue`,
      #14–#16 `help wanted` (engine audits).
- [x] First outside contributions merged (2026-11-24): #6 and #7 fixed in PRs #23 and #24; tasks
      removed from the contributing guide's list.

**Recommended at or soon after the announcement**
- [ ] Zenodo DOI for the release (7.13b), so researchers can cite a fixed snapshot. *Blocked: maintainer action (Zenodo deferred).*
- [x] Branch protection on `main` (2026-11-23): CI jobs test (3.11), test (3.12) and docs-and-evidence
      required, also for admins; no force pushes or deletion.
- [x] GitHub repository description and topics (2026-11-23): description matches the docs site
      (no "audited" or "institutional"), homepage is the docs site, 20 topics.
- [ ] Optionally enable GitHub Discussions for questions. *Blocked: maintainer action (GitHub settings).*

**Disclosed limitations (follow-up work, not blockers)**
- [x] Engine audits for the order book, Black-Litterman and HRP (7.3, #14-#16, 2026-12-01): HRP follows López de
      Prado (2016) and reproduces Exhibit 7 (it clustered on d, used the covariance trace and crashed on the paper's
      data); Black-Litterman reproduces Idzorek (2004) Table 6; the order-flow imbalance counts price moves (Cont,
      Kukanov and Stoikov 2014). `docs/validation/execution.md`.
- [x] ROADMAP 2.5 corrected (2026-12-10): reference-checked against QuantLib 1.44 and Hagan et al. (2002);
      2.2 and the Phase 4 goal no longer claim formal verification; the claims linter covers ROADMAP.md. No
      other audit in ROADMAP was still listed as pending.
- [x] Validation pages for sustainability and forensics at the depth of `fixed_income.md` (2026-12-10): per
      function, conventions, checks, references, measured errors (hand-computed cases and exact rational
      arithmetic on 2,000 seeded cases per function) and status. The audit fixed eleven bugs (seven in sustainability, four in the forensic scores): values exactly at
      a limit pushed across it by float rounding (WACI, covenant coverage, Beneish cut-off, Altman zone edge),
      NaN, infinite and negative inputs accepted (a NaN Beneish input reported "LOW RISK"), Beneish zero
      denominators, 0.0 and infinity reported for undefined ratios, and cancellation in the EBIT decline.
- [ ] Beneish: four indices fall back to 1.0 (neutral) when their ratio is undefined (GMI when this year's
      gross margin is zero, AQI when last year's denominator 1 − (CA + PP&E)/TA is zero, DEPI when this
      year's depreciation is zero, LVGI when last year's leverage is zero).
    - [x] Slice 1 (2026-12-24): reported in `neutralised_indices` (with the reason), the risk assessment and
          the MCP result.
    - [ ] Slice 2: check what Beneish (1999) does with such firms before choosing between neutralising and
          refusing (`docs/validation/forensics.md`). *Blocked: the paper (Financial Analysts Journal 55(5),
          doi:10.2469/faj.v55.n5.2296) is members-only at CFA Institute; needs a copy from the maintainer.*
- [ ] MCP tool descriptions with one or two worked examples and explicit units, for the tools with many or
      nested inputs (Greeks, bonds, Black-Litterman, covenant paths). The QRD paper traced a vega error to a
      description that did not state the unit of the nested Greeks.
- [ ] Weighted MaxSMT over competing readings of one figure, extending `diagnose_identities`: identities are
      hard constraints and each reading is a soft one weighted by its source (XBRL above the 10-K PDF
      parser). Report the chosen reading with the alternatives and a tie flag, never an arbitrary pick.
      Hand-solved cases first. The real case, XBRL against the PDF parser on Apple's FY2026 10-K, needs the
      PDF downloaded by hand (it is not redistributed); more parsers after roadmap 1.5.
- [ ] Corporate-finance building blocks in `core/`, each checked against QuantLib or a cited worked example
      (architecture RFC review, 2026-12-10):
    - [x] Day-count fractions and compounding conversions, cross-checked against QuantLib (2026-12-10):
          `core/daycount.py`, seven conventions with QuantLib 1.44's rules (0 differences on 60,401 date
          pairs each), simple, compounded and continuous conversions (3.0e-15 relative against 60-digit
          `decimal`); Tutorial 07; `docs/validation/fixed_income.md`. Part of the bonds engine, so the
          engine and tool counts quoted in the QRD paper are unchanged.
    - [ ] Day counts and rate conversions as MCP tools (`compute_year_fraction`, `convert_interest_rate`),
          so an agent names the convention and the tool counts. Changes the tool count (32) that the QRD
          paper quotes: after the paper is submitted, or update the paper with it.
    - [x] XNPV and XIRR (2026-12-19): `core/corporate_finance.py`, bracketed Brent search with a residual
          check; unique when the flows change sign once (Descartes), otherwise every rate found is named and
          the function raises unless a bracket picks one (instead of a warning). Excel's documented examples,
          60-digit `decimal`, `np.roots`; Tutorial 14; `docs/validation/corporate_finance.md`. Open: an MCP
          tool (changes the tool count), periodic NPV/IRR and modified IRR.
    - [ ] WACC, FCFF and FCFE, terminal value and the enterprise-to-equity bridge, against textbook worked
          problems (choose and cite them first).
    - [ ] A ratio engine whose outputs carry their inputs' citations (margins, DuPont, working-capital days,
          leverage and coverage).
- [ ] Bank statement template (interest income and expense, provisions, loans and deposits; no cost of revenue)
      so that JPMorgan's 10-K is read instead of refused, with the bank balance identity checked in Z3 (the
      banks part of 7.5). *Blocked: needs `LILAVATI_SEC_USER_AGENT` to fetch the filing (no cached copy).*
- [ ] Johnson & Johnson's 10-K is refused because it has no operating-income or paid-in-capital line: decide
      whether the model should derive or waive those lines, test it on the filing and record it in
      `docs/validation/connectors.md`. *Blocked: needs `LILAVATI_SEC_USER_AGENT` to fetch the filing.*
- [ ] Connectors slice of the engine audits (7.3): compare the filing-anchored extraction with an independent
      source (SEC's Financial Statement Data Sets or the XBRL frames API) on the five pilot companies.
      *Blocked: needs sec.gov reachable from the environment and a SEC contact (`LILAVATI_SEC_USER_AGENT`).*
- [x] Statement graph slice of the engine audits (2026-11-27): no equity plug (the balance check held for
      any input), CFO includes the working-capital changes, retained earnings roll forward, the opening
      balance sheet must balance, scenario branches keep every driver (they dropped receivable and payable
      days), the research agent opens the graph at the filing's balance sheet. Hand-checked
      (`docs/validation/statement_graph.md`); still not reference-checked.
- [ ] Statement graph: check against a published three-statement worked example (an independent double-entry
      ledger agrees on 201 cases, 2026-12-01), and model the lines it holds constant (debt issuance and repayment, dividends and buybacks, inventory).
- [x] Tutorial for the statement graph and the scenario tree (2026-11-29): Tutorial 11, agent first (the
      research agent's scenarios on Apple's FY2026 10-K, offline), then an opening balance sheet, a driver
      shock on a copy, scenarios as a model would hand them over, a wiring fault that fails the check and
      absurd drivers that pass it.
- [x] Scenario tree bug in `DeepFinancialAgent` (2026-11-30): weighted figures dropped a pruned branch's
      probability (net income −3.0 over the 70% kept, −23.15 over all), returned 0.0 when every branch failed
      the balance check, and accepted probabilities that did not sum to one (0.9 + 0.9 gave 324 when each
      branch earns 180). Scenarios are now checked; the weighted figures are the expected value over every
      branch with `pruned_probability` next to them, `None` when a branch does not balance. Tutorial 11
      Step 4 tabulates the branches with pandas.
- [ ] MCP tool for the scenario tree, so an assistant can call it instead of running Python (Tutorial 11):
      opening balance sheet, drivers and scenarios in, branches with the balance check out. After the
      scenario-tree fix above.
- [ ] Use your own model: Ollama and vLLM (maintainer request, 2026-11-30). The client already sends both
      through their OpenAI-compatible APIs and has presets (`llama3-fin-8b`, `vllm-finance-70b`), but a user
      cannot pick a model without writing code, neither has a live test, and no page shows how. Do: one way
      to choose provider, model and base URL (environment variables, and `--provider ollama|vllm` in the run
      scripts); check the presets name models those servers actually serve; a round-trip test against
      vLLM's documented OpenAI-compatible format and an opt-in live test against a local Ollama; a tutorial
      step running an agent workflow (Tutorial 11's scenarios or the extraction agent) on a local model;
      README, `docs/integrations.md`, FAQ.
- [~] FINOS Workspace (maintainer request, 2026-12-30): `examples/integrations/finos_workspace.py`, a credit app
      with three widgets linked to MCP tools over streamable HTTP; checked against the v0.1.0 contract;
      Tutorial 16. Open:
    - [ ] Run it inside a Workspace deployment (Connect Backend with Validate widgets, the shared inputs, one
          agent question citing a widget) and record the version. *Blocked: needs Docker, which the maintainer's machine does not have.*
    - [ ] Custom agent for Workspace (`agents.json`, streamed answers) over `NeuroSymbolicAgent`, with checks as
          status steps and sources as citations. *Blocked: after the run inside a deployment.*
- [x] `FixedIncomeEngine.solve_merton_model` refuses non-finite inputs, naming them, and a discounted debt that
      overflows or underflows (2026-12-30).
- [ ] `solve_merton_model` returns a credit spread of 0 when V − E rounds to zero or below, although default is
      almost certain (found 2026-12-30; example in `docs/validation/fixed_income.md`). Compute the debt value as
      V·N(−d1) + D·e^{−rT}·N(d2), which has no cancellation, and check it against 60-digit arithmetic.
      Correctness fix.
- [ ] `FixedIncomeEngine.analyze_bond` does not check that its inputs are finite (found 2026-12-30): NaN in the face
      value, coupon rate or yield returns NaN as a price, an infinite yield raises ZeroDivisionError and an infinite
      maturity OverflowError. Correctness fix.
- [ ] Tutorials use familiar packages for extracted data (maintainer direction, 2026-11-30; developer skill
      section 4): pandas, statsmodels and scikit-learn are installed and usable now. Plotting (matplotlib)
      and deep learning (PyTorch, CPU-only, skipped in CI) need a `tutorials` extra in `pyproject.toml`.
      *Blocked: maintainer decision (new dependency).*
- [ ] Live-data validation of the connectors (7.5): SEC XBRL piloted on five companies. Open here: 10-Qs
      (cash flows are year to date) and banks (their own statement template). The 10-K PDF parser's second
      issuer and a second Ind AS company are separate items below, blocked on downloads.
      *Blocked: needs `LILAVATI_SEC_USER_AGENT` for live EDGAR (not set on 2026-12-10).*
- [x] Fiscal-year three-statement path now filing-anchored, without placeholders (2026-11-23).
- [x] Ind AS crosswalk and 10-K PDF parser: no zero-fill or substitutes; real cash and balance checks
      (2026-11-23).
- [ ] Pluggable PDF parser connectors (roadmap 1.5): a backend interface so pypdf, pdfplumber, layout and
      OCR parsers share the statement mapping and checks; per-backend validation on the same filings; one
      filing-connector interface across XBRL, HTML and PDF. *Blocked: after reviewer feedback.*
- [x] Ind AS crosswalk on real audited results, line by line against the printed statements (7.5;
      2026-11-24: Maruti Suzuki FY2025-26 consolidated; all checks hold; the exchange filing folds
      right-of-use assets into PP&E).
- [ ] Ind AS (roadmap 1.3): a standalone statement and a second company (the exchange's filing is now read directly,
      `connectors/nse_integrated_filing.py`; plan under "India exchange XBRL" in Phase 10). *Blocked: needs filings downloaded by hand by the maintainer.*
- [ ] 10-K PDF parser on a second issuer (labels are Apple's today) (7.5); list prior-year items not found
      (only current-year items are in `missing_items`); footnote markers such as "(1)" after a label are
      read as −1. *Blocked: needs a second issuer's 10-K PDF downloaded by hand (the second sample PDF is Apple's again).*
- [x] `ProvenanceGate(store)` resolves citations against a `SourceStore` of the sources read (2026-11-23);
      without a store it still checks the form only.
- [x] `FinancialResearchAgent` builds its dossier from one 10-K's reported figures (2026-11-24); live on
      Apple, Microsoft, Walmart and Nvidia (Nvidia rejected by the Beneish growth effect; see
      docs/validation/forensics.md).
- [ ] Larger evidence base, real-document, look-ahead and multi-step tracks (7.13c, 7.14–7.16).
- [ ] Scheduled live-model CI job (7.21b); live Anthropic tool-calling run (7.22). *Blocked: needs a CI secret and an Anthropic API key.*

## Reviewing model answers like a practitioner (2026-12-17)

Public job descriptions for paid "AI trainer" roles in finance and accounting (quantitative analyst,
accountant, credit analyst, auditor, actuary, investment banker, FP&A, economist, tax; read 2026-12-17)
all describe one loop: write prompts that probe the model, review its answers for flawed derivations,
misused models, misread data, misapplied standards and entries that do not reconcile, then write the
correct analysis with the working shown. Līlāvatī covers the first and third steps for its engines (bench
cases; every number from a tool). These items add the review step and the topics the roles test that we
lack. Our tutorials and cases use our own wording, not the job pages'.

- [x] Review workflow, slice 1 (2026-12-18): `lilavati.bench.review` (`review_record`, `review_results`)
      for the accounting-identity (T1) and bond (T2) tracks, on stored records (no API key); finding classes
      no answer, missing key, wrong value, misread input (tool argument against the case's input),
      changed after the tool; notes for transcription, repeated calls, rejected calls and "consistent
      with" probes (named misreadings, never a cause); the corrected analysis with each tool call.
      `scripts/review_replies.py`, Tutorial 12, `tests/test_review.py` (planted faults; four mutations
      of the reviewer caught). On the 92 stored replies: 28 with faults; answer faults exactly where the
      stored score is below 1; Qwen3.8 27B's four tool-arm T1 runs passed CFI and CFF as positive numbers
      in 8 identical calls each; the probes match 4 of the 6 wrong bond prices (3 are a par price of 100).
- [ ] Review workflow, slice 2: a model extracts inputs, method and intermediate values from a free-text
      answer (extraction only, no arithmetic), then slice 1 checks them; quotes checked against the reply
      text. *Blocked: needs API budget for the evaluation runs.*
- [ ] Review workflow, slice 3: options track (Greeks units, vega per vol point) and an MCP tool
      `review_answer`. The tool changes the tool count the QRD paper quotes: after submission.
- [ ] Rubric with two parts: what code checks (numbers, identities, conventions) is scored by code;
      judgement (assumptions, explanation) is recorded for a human grader, separately. Unblocks the
      deferred education/conceptual-competency track once graders exist.
- [x] Journal-entry checker (accountant roles, 2026-12-18): `core/journal.py`: entries checked (balanced,
      at least two lines, known accounts, one side per line, valid amounts), trial balance with abnormal
      balances and the accounting-equation groups, a reported trial balance compared account by account;
      exact decimals. Checked against a hand-calculated month and exact rational arithmetic on 40 random
      journals; Tutorial 12 Step 6; `docs/validation/journal.md`. The OpenStax example is not used (CC
      BY-NC-SA 4.0, no AI ingestion). Separate from the ledger in `test_statement_graph_reference.py`.
      Open: tie the trial balance to the statement identities with `diagnose_identities` when a model
      reports statements; an MCP tool (changes the tool count).
- [x] Value at risk and expected shortfall (quant roles, 2026-12-19): `core/risk.py`, historical, normal,
      lognormal and Monte Carlo VaR and ES; Monte Carlo option prices with antithetic and control variates
      checked against Black-Scholes; Basel (1996) traffic light against Tables 1 and 2 as printed (read from
      bis.org); Tutorial 13; `docs/validation/risk.md`. Open: covariance VaR for several positions, Kupiec and
      Christoffersen tests (read the papers first), an MCP tool (changes the tool count).
- [ ] Deal arithmetic (investment banking, PE, equity research), after XNPV/XIRR and WACC/FCFF above:
      accretion and dilution with the financing stated, and sources equal uses as a Z3 identity.
      Reference: a cited worked example.
- [x] Debt service coverage ratio with the cash flow available for debt service stated (credit roles,
      2026-12-22): loan payments and balances, DSCR against a minimum (exact), debt yield, breakeven ratio and
      LLCR in `core/corporate_finance.py`; OTS Examination Handbook 210 Appendix A (2009) worked example, OCC
      (2022) and SAMA (2020) definitions, exact amortisation schedules; two OTS figures are the source's slips;
      Tutorial 14 Step 5. Open: interest-only, balloon and sculpted repayment; PLCR; an MCP tool (changes the
      tool count); CDS hazard rates stay in the README's planned list (QuantLib as reference).
- [ ] Audit roles: Benford first-digit and first-two-digit tests in the forensics engine, and monetary-unit
      sampling sample sizes (verify Nigrini and the AICPA sampling tables before citing). Materiality stays
      a judgement for the rubric's human part.
- [x] Variance bridge (FP&A, 2026-12-22): `core/variances.py`, price, volume, mix, quantity, market share and
      market size variances summing exactly; CPA Ireland's worked example (Currie 2024) and the definitions in
      exact arithmetic; Tutorial 12 Step 7; `docs/validation/variances.md`. Open: cost variances (materials,
      labour, overheads, mix and yield), planning and operational variances, an MCP tool.
- [ ] Chain-ladder reserving (actuary roles): development factors and Mack's standard error on the
      Taylor-Ashe triangle (verify Mack 1993 before citing; the `chainladder` package as a test-only
      cross-check needs a dependency decision).
- [x] Regression diagnostics for the economist roles (2026-12-29): `core/regression.py`, OLS with HC0-HC3 and
      Newey-West standard errors (statsmodels) reported with their assumptions, Durbin-Watson, Breusch-Godfrey,
      Breusch-Pagan and VIF; Stata's printed results and exact arithmetic; Tutorial 15;
      `docs/validation/regression.md`. The market-timing regressions take `cov_type="HAC"`. Open: lag-selection
      rules and fixed-b critical values (read the papers first), clustered errors, an MCP tool (changes the tool
      count). Local projections (below) can now use the HAC errors.
- Not adopted: tax treatment. The roles' main failure is citing outdated code sections; checking it needs
  versioned statute text per jurisdiction, which we cannot test against a reference.

## Timing tests (brainstormed with the maintainer, 2026-12-25)

"Timing" covers five separate questions. They are built one after another, in this order, one pull request
each, with a primary source read before any formula is coded.

- [x] 1. Market-timing tests of a fund's returns (2026-12-25): `core/market_timing.py`, Treynor-Mazuy and
      Henriksson-Merton regressions (HC1 default) and the Henriksson-Merton nonparametric test with exact
      critical values; all 27 critical values of Henriksson and Merton's (1981) Tables II.1-II.3, exact OLS
      and HC0-HC3, simulated timers (eqs. 22-24); Tutorial 09 Step 8; `docs/validation/market_timing.md`.
      Open: Treynor and Mazuy (1966) not read (HBR archive closed); an MCP tool; multi-factor and conditional versions.
- [~] 2. Point-in-time and look-ahead. Done 2026-12-25: `BiTemporalWarehouse.vintages` and
      `detect_look_ahead` (values used checked against stored vintages: known, superseded, later vintage, not
      yet filed, unmatched), the store now keeps scale and filing type (it dropped them), and the benchmark TPI
      checks each fact against its own case's cutoff (it used the latest of all cases); Tutorial 09 Step 9;
      `docs/validation/temporal.md`. The gate already compared filing dates, not period ends. Open: value-based
      TPI in the benchmark with the poisoned-corpus track (7.15; needs cases with vintages and model runs);
      a run with no citations reports TPI 1.0; real vintages (SEC amendments, ALFRED).
- [~] 3. Backtest timing. Done 2026-12-25: `core/backtest_timing.py`, walk-forward splits (expanding or
      rolling, gap, purged labels; equal to scikit-learn's TimeSeriesSplit on 135 settings), a causality check
      (recompute on data cut at bar t; centred means, full-sample z-scores and backward shifts caught) and
      returns lagged one bar (same-bar fills refused unless asked); Tutorial 09 Step 10. Open: purged K-fold and
      CPCV against López de Prado's code or skfolio (licence and a test-only dependency to ask about).
- [ ] 4. Latency: `scripts/benchmark_latency.py` measured in CI or recorded in the results manifest, with a
      regression guard; numbers quoted only from a stored run. *Blocked: changes CI or the results evidence; needs the maintainer's
      decision (a CI job, or a stored run in `results/` with its manifest entry).*
- [ ] 5. Event studies: abnormal and cumulative abnormal returns around an event date (market model,
      estimation and event windows), with the test statistics of a cited source (read it first). *Blocked: needs a source we may read: MacKinlay (1997, JEL) is AEA
      members-only and SSRN (Kothari and Warner, abstract 608601) refuses automated access; a copy the maintainer
      downloads by hand into `data/raw/` would do.*

## Phase 9 (months 1–3): contracts and evidence

- [ ] `VerifiedResult` contract on top of `SourcedValue`; adopt it in all MCP servers. Typed quantities:
      currency, scale, instant or duration, accounting basis (US GAAP, Ind AS, IFRS, non-GAAP) and
      consolidation scope; adding a stock to a flow, or mixing scales or currencies without a dated FX
      citation, raises. (The Maruti exchange filing and Walmart's two revenue totals are the motivating
      cases.)
- [ ] Evidence ledger built from tool traces; replay of a recorded trace with tolerance comparison. Derived
      outputs carry their inputs' citations, the engine version and commit, and the checks run (a
      provenance graph; W3C PROV serialisation optional).
- [x] Z3 beyond point checks (2026-11-25): `diagnose_identities` (MaxSMT: smallest sets of figures that
      explain every failed identity, with implied values; an unsat core for explanation), fed to the
      reflection prompt by `SMTBalanceGate`; `minimum_debt_repayment` (exact optimum meeting leverage and
      coverage together, `z3.Optimize`); `check_covenants_over_ranges` (no breach for any input in a box,
      or a counterexample). MCP tools; reference tests against closed forms and hand-solved cases.
- [x] Z3 multi-period covenant paths with linked inputs (2026-11-25): interest on each year's opening debt,
      amortisation, cash sweep (fixed or leverage grid), leverage step-downs, coverage and minimum
      liquidity over yearly EBITDA and rate ranges; smallest upfront repayment; corners can miss breaches.
- [ ] Z3 next: trailing-twelve-month EBITDA for quarterly tests, revolver draws, dividends and fixed-charge
      cover; equity-cure mechanics per a named credit agreement's definition.
- [x] Financial ML: purged and embargoed K-fold and combinatorial purged CV (7.4), with the Deflated
      Sharpe Ratio and the probability of backtest overfitting (2026-11-26; `core/backtest_overfitting.py`,
      two MCP tools, Tutorial 09). DSR reproduces the authors' worked example (0.9004); PBO matches
      Algorithm 2.3. Open: check the CV splits against AFML snippets 7.1-7.3 or skfolio (a test-only
      dependency needs approval); estimate the effective number of trials (correlated trials); the
      minimum track record length.
- [ ] Derivatives: static no-arbitrage across a surface: total implied variance non-decreasing in
      maturity (calendar) and the Durrleman density condition (verify Gatheral and Jacquier before citing).
- [ ] Agent workflows (roadmap 4.10, [docs/agent-workflows.md](docs/agent-workflows.md)): extraction with
      diagnosis-driven repair evaluated on the pilot 10-Ks with four models (2026-11-25, x1 and x2:
      checker and label faults fixed, then 240 of 240 correct in one pass, nothing to repair). Next: the
      same arms on inputs where models misread (PDF page text, 10-Q columns, Ind AS reports in lakhs or
      crores), plus the no-provenance-check ablation; build the covenant-monitoring agent (terms and guidance
      read with quotes, paths checked by tools); an answer gate rejecting numbers no tool or source
      produced. Record token usage in traces.
- [ ] Benchmark process metrics: whether the final answer quotes tool outputs unchanged (no re-rounding or
      unit drift), unit-trap and mixed-scale tables, instructions injected into filing text, and tokens,
      tool rounds and latency in the manifest (accuracy against cost).
- [ ] Tool-exposure ablation (architecture RFC review, 2026-12-10): the same paired cases with all 32 tools
      at once, with one role server, and with the example-bearing descriptions; record tokens and tool
      rounds. Measure this before building any code-execution surface. *Blocked: needs API budget (Groq runs).*
- [ ] Benchmark v2: all 7 tracks generated, 20+ cases per track, 3+ samples per model, private seed.
      Tighten the bond tolerance (0.5% now): on all four generated v3 bond cases, semiannual coupons move
      the price by 0.07% to 0.41%, so a reply with the wrong coupon frequency scores as right (Tutorial 12,
      Step 5). The tolerance is part of each case's hash, so this needs new cases, not an edit.
      *Blocked: the bigger benchmark run needs API budget; after reviewer feedback.*
- [ ] Abstention cases (missing or contradictory inputs, where the right answer is "cannot conclude").
- [ ] Real-document cases: SEC EDGAR for 2 issuers and one Ind AS annual report (7.5, 7.14).
- **Gate:** a paired tool/no-tool result whose CI excludes zero on non-saturated cases, written up
  as a short paper (deterministic execution for probabilistic financial agents).

## Phase 10 (months 3–6): narrow data commons, driven by the benchmark

- [ ] Licence review per source (see corrections); record the result in a dataset card.
- [ ] Connectors (roadmap 1.2): SEC EDGAR company facts (filing-anchored extraction done, 2026-11-23), ALFRED vintages,
      World Bank, RBI DBIE and MOSPI release snapshots (licence check first). *Blocked: after reviewer feedback.*
- [ ] **India exchange XBRL** (outside review, assessed 2026-11-26). Facts checked: SEBI's Integrated
      Filing circular of 31 Dec 2024 (Governance in XBRL only from the quarter ended March 2025;
      Financial within 45 days of a quarter, 60 after the year); BSE made XBRL results mandatory from
      1 April 2017; MCA's Ind AS filing manual allows no extensions to the core taxonomy; MCA exempts
      banks, insurers, NBFCs and housing finance companies from XBRL financial statements. Confirmed
      from NSE's taxonomy archive (2026-11-26): SEBI's Integrated Filing Finance Taxonomy is
      `in-capmkt`, version 1.0 of 2025-01-31, 507 elements, with sections for the results, the
      statement of assets and liabilities and direct and indirect cash flows; the Maruti filing for
      the year tags all three. NSE's `..._iXBRL_WEB.html` link is a page rendered from the XBRL
      (labels, no tags), not inline XBRL. Not confirmed, do not repeat until checked: "~893" BRSR tags,
      the power-sector exemption (MCA's FAQ and the rule text disagree), whether insurers now file
      results in XBRL. Scope 3 is, as far as known, a voluntary (leadership) BRSR indicator: check the
      format before relying on it. Steps:
  - [ ] Access: ask NSE and BSE for written consent or a research licence, including permission to keep
        one or two filings as test fixtures; read BSE's terms. Until then no fetcher: the reader takes a
        file the user supplies, real filings stay in git-ignored `data/raw/`, and committed tests use
        synthetic pages. *Blocked: maintainer outreach to NSE and BSE.*
  - [x] Reader for NSE's rendered page (`connectors/nse_integrated_filing.py`, 2026-11-26): sections,
        columns, headings, Indian digit grouping; labels mapped to the crosswalk; nothing filled; every
        figure cited to the page's hash. Maruti FY2026 consolidated: 26 of 26 earlier manual readings
        and 26 of 28 printed items equal (two definitional differences reconciled); identities hold.
        Tutorial 10.
  - [ ] The XBRL instance itself (element names and contexts, no label table), if NSE publishes it
        for download: ask the maintainer to look for an XML link on the filing's row. *Blocked: maintainer to look for the XML.*
  - [ ] Maruti's standalone filing and a second company (another sector); a quarterly (non-Q4) filing,
        whose balance sheet and cash flows are half-yearly. *Blocked: needs filings downloaded by hand by the maintainer.*
  - [ ] Banking, NBFC and insurance formats (their own taxonomies in NSE's archive). *Blocked: needs filings downloaded by hand by the maintainer.*
  - [ ] Point in time: the submission time from NSE's file name as knowledge time (read, not yet used
        by the bi-temporal store); re-filed results become restatement cases (below).
  - [ ] BRSR XBRL reader for the sustainability engine: Scope 1 and 2 emissions, energy and water, with
        units and the reporting boundary; element names from the BRSR taxonomy (in NSE's archive,
        versions 2023-06-30 to 2025-05-31); BRSR Core assurance flag; validate two companies against
        their BRSR PDFs. *Blocked: needs BRSR filings downloaded by hand by the maintainer.*
  - [ ] MCA AOC-4 XBRL (full statements with notes): deferred. No free bulk access found (paid per
        document on MCA V3); revisit if MCA grants research access. *Blocked: no access to MCA filings.*
  - [ ] An MCP tool for the reader (it would need the page's content or a path under `data/raw/`).
- [ ] Typed macro series (frequency, unit, nominal or real, base year, seasonal adjustment,
      transformation, stock or flow, release time) and conversion tools (rebasing, SAAR and year-on-year,
      deflating); a release calendar so an observation is usable only after its publication time.
- [ ] Restatement cases: one period, two filing dates (10-K/A, Ind AS prior-period adjustments), as
      reported against as restated.
- [ ] Counterfactual twins for look-ahead: anonymised names, shifted dates, controlled perturbations; the
      accuracy gap between originals and twins estimates parametric leakage. A split built only from
      filings published after the evaluated models' cutoffs.
- [ ] Comparability adjustments between US GAAP and Ind AS where they differ (leases; classification of
      interest and dividends in the cash flow statement), checked against the standards' text first.
- [ ] Curated India set (about 20 companies) with provenance and licence notes per source. *Blocked: needs NSE/BSE consent and filings downloaded by hand.*
- [ ] Minimal ontology: about 30 canonical metrics used by the benchmark and tutorials, mapped
      across US GAAP, IFRS and Ind AS, with consolidated/standalone, audited/unaudited, reported/derived,
      restatement links.
- [ ] Point-in-time track with a poisoned corpus (7.15).
- **Gate:** a point-in-time leak measured on a real vintage dataset.

## Macro-financial track (after the vintage connectors; Phases 10–11)

- [ ] Identity checks on macro scenarios: sectoral balances, balance of payments, and government debt
      dynamics, with `z3.Optimize` for the debt-stabilising primary balance.
- [ ] Engines with reference checks (statsmodels and the original papers): Hamilton (2018) regression
      filter, local projections (Jordà 2005) with HAC errors, Taylor rules.
- [ ] Transmission into existing engines: a rate or inflation shock moves the Nelson-Siegel curve, then
      bond prices, covenant headroom and Merton default probability; a tutorial from a central-bank
      shock to a covenant breach.
- [ ] Benchmark track on vintages: questions whose answer changed between the first and a revised
      estimate. *Blocked: needs the vintage connectors (after reviewer feedback).*
- **Gate:** a look-ahead leak measured on real ALFRED or RBI vintages; each engine checked against a
  reference.

## Phase 11 (months 6–9): multi-agent reliability as research

- [ ] Architecture ladder on LangGraph with constant model, data, questions and budget: no tools;
      tools; two agents; committee; committee + verification; + point-in-time data.
- [ ] Plan validation against the tool registry; disagreement resolved by evidence, not majority.
- [ ] Measure accuracy, unsupported claims, cost per successful task, latency, replay consistency.
- **Gate:** pilot Līlāvatī Financial AI Reliability Report v0, with sample sizes stated.

## Phase 12 (months 9–12): Academy and community

- [ ] Three learning pathways (students, practitioners, researchers/AI engineers) built from the
      tutorials and course; executable lessons with a deliberately wrong AI answer to correct.
- [ ] Pilot the course with one university; collect instructor feedback. *Blocked: maintainer action.*
- [ ] Student benchmark competition on a private seed. *Blocked: maintainer action.*
- [ ] Static trace viewer (HTML from recorded tool traces) for grading student agents and for audit.
- **Gate:** outside contributors landing validated engines through the skills and review process.

## Enterprise-quality track (runs alongside all phases)

- [x] One goal per day (2026-11-26): `lilavati-daily` skill (open, pick, goal card, build, prove, close;
      a "go" on the card approves the merge once checks and CI pass); `scripts/next_goal.py` ranks the
      unblocked items here; `scripts/check_all.py` runs every check; `*Blocked:*` and `*Due:*` markers,
      a test checks that waiting items are marked.
- [ ] Semantic versioning; API stability and deprecation policy.
- [ ] Coverage reporting; CI for docs, examples, tutorial code and `scripts/` lint.
- [ ] Dependency vulnerability scanning, SBOM, signed releases.
- [ ] Authentication option for the API server; threat model for agent tool use (prompt injection
      from retrieved documents, tool permission boundaries).
- [ ] Maintainer team with CODEOWNERS per engine; response targets; release cadence. *Blocked: maintainer action.*
- [ ] Independent audit of the core engines before any "production" language. *Blocked: needs an outside auditor.*

## Decisions for the maintainer

1. Primary audience for the next 6 months: researchers (recommended), students or practitioners?
2. India as flagship geography: yes or no; who owns the licensing checks?
3. Capacity: solo or team; this decides whether Phases 10–12 run in sequence or in parallel.
4. Funding and partners: grants or a university partner would change the timeline.
5. Import name, before the first PyPI release: `import lilavati` collides with PyPI's `lilavati` 1.0.0
   (Project-Leelavati, 2024, MIT) and with udgamlabs/lilavati (a 95M-parameter model, October 2026,
   installed from git). Keep it with a note, or rename to `lilavati_finance` while that is still cheap.

### Papers and files to download by hand (added 2026-12-25)

We read only official or openly licensed copies, and we do not get past paywalls, captchas or bot protection.
These sources block an item; if you have legitimate access, save the file in the git-ignored `data/raw/` (it is
never committed) and say which item it is for.

| Source | Where | Unblocks | Why we could not read it |
| :--- | :--- | :--- | :--- |
| Kothari, S. P. and Warner, J. B., "Econometrics of event studies" (working paper; chapter in Eckbo (ed.), *Handbook of Corporate Finance: Empirical Corporate Finance*, vol. A, 2007) | SSRN abstract 608601 (free with an SSRN account) | timing item 5, event studies | SSRN returns 403 to automated access |
| MacKinlay, A. C. (1997), "Event studies in economics and finance", *Journal of Economic Literature* 35(1), 13-39 | AEA (members) or JSTOR | timing item 5 (alternative to the above) | AEA members only; copies on course pages are unofficial |
| Beneish, M. D. (1999), "The detection of earnings manipulation", *Financial Analysts Journal* 55(5), doi:10.2469/faj.v55.n5.2296 | CFA Institute (members) | Beneish slice 2 (neutralise or exclude undefined indices) | members only; the author's page returns 404 |
| Treynor, J. and Mazuy, F. (1966), "Can mutual funds outguess the market?", *Harvard Business Review* 44 (July-August), 131-136 | HBR archive | timing item 1, to confirm the quadratic specification at its source (today taken from Henriksson and Merton) | HBR archive closed |
| Nigrini's Benford tables and the AICPA audit sampling guide | publisher or AICPA | audit roles: Benford tests and monetary-unit sample sizes | not yet looked for an open copy |
| Newey, W. K. and West, K. D. (1987), *Econometrica* 55, 703-708, doi:10.2307/1913610 (NBER technical working paper 55) | JSTOR or NBER | confirms the HAC formula at its source (today taken from Stata's manual) | NBER refused the automated download (403) |
| Mack, T. (1993), the chain-ladder standard error (title and venue to verify) | to find | chain-ladder reserving | not yet looked for |

### Pending decisions (added 2026-12-25)

1. Latency (timing item 4): a CI job running `scripts/benchmark_latency.py` with a regression guard, or a stored
   run in `results/` with its manifest entry? Either changes CI or the published evidence.
2. Test-only dependencies: skfolio (to check purged K-fold and CPCV; licence first) and `chainladder` (to
   cross-check chain-ladder reserving).
3. The `tutorials` extra: matplotlib for charts; torch CPU-only, skipped in CI.

## Architecture RFC of 2026-12-10: decisions

An outside RFC proposed nine work packages. Its evidence was the file tree of 24 November and ROADMAP.md
up to item 4.7, so much of it was done or already planned (Phases 9-12). The items worth adopting are
above. Recorded here so that agents do not redo them:

- No code-execution ("Code Mode") tool surface for now: model-written glue code would do arithmetic
  outside the validated engines. Revisit after the tool-exposure ablation (Phase 9).
- Deferred tool search is the client's job (Claude Code defers MCP tools). The servers keep tool names
  and descriptions clear and searchable.
- One agent kernel, `runtime.NeuroSymbolicAgent`, which `framework/` already wraps.
- Raw results stay in git (3.2 MB): the `--check` scripts and the manifest test read them.
- Validation statuses stay the four in `validation_status.py`, with no parallel tier scheme.
- Optional PDF parsers: permissive licences only (roadmap 1.5).
