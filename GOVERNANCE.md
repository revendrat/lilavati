# Governance

## Roles

- **Maintainer:** Revendranath Tirumalsety ([@revendrat](https://github.com/revendrat)) created the project
  and maintains it. The maintainer reviews and merges pull requests, sets the roadmap, cuts releases and
  enforces the [Code of Conduct](CODE_OF_CONDUCT.md).
- **Contributors:** anyone whose pull request, review, issue, benchmark case or validation report is
  merged or acted on. Contributors are credited in the git history and, for releases, in
  [CHANGELOG.md](CHANGELOG.md).

## How decisions are made

- Day-to-day changes are decided in the pull request: a change is merged when the checks in
  [CONTRIBUTING.md](CONTRIBUTING.md) pass, CI is green, and review finds nothing blocking.
- Correctness decides disputes about numbers. A disagreement about a formula is settled by an
  independent reference (a paper, a textbook, QuantLib or another established library), recorded in
  `docs/validation/`, not by preference.
- Larger changes (a new engine or MCP server, a change to a public API, the benchmark's scoring, or the
  licence) start as an issue, so the reasoning is public before the code is written. The roadmap
  ([ROADMAP.md](ROADMAP.md)) and task list ([TODO.md](TODO.md)) record what was decided.

## Becoming a maintainer

The project would like more maintainers. A contributor with a record of several merged pull requests
and careful reviews, who has worked within the validation rules, may be invited to become a
maintainer with merge rights for one or more areas (for example an engine pillar, the benchmark or the
documentation). Contributors may also ask.

## Changes to this document

Changes to governance are proposed in a pull request and stay open for at least seven days before
merging.
