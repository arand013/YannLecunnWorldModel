# CTI Project Checklist

Use this checklist to keep project scope, decisions, and handoffs consistent. Update it when an issue is approved, implemented, reviewed, or deferred. A checked box means there is evidence in the linked issue, pull request, test output, or document; it does not mean the work was merely discussed.

## Source of truth

- [ ] Each implementation task has an approved GitHub issue with objective, scope, non-goals, dependencies, acceptance criteria, and required evidence.
- [ ] The issue names the roadmap phase and links to the relevant roadmap section.
- [ ] Link this checklist from the repository agent instructions and each active CTI issue so agents reliably read it; reconcile existing local edits before changing shared instruction files.
- [ ] If the issue, roadmap, repository instructions, or this checklist conflict, stop and ask the project owner which one governs; do not guess or silently expand scope.
- [ ] Record decisions and approved deviations in the issue or a linked decision log.

## Project guardrails

- [ ] Keep `src/counterfactual_wm/` and the CTI application package `src/cti/` separate.
- [ ] Keep market work offline, historical, or paper-trading only unless a separately reviewed project decision changes the scope.
- [ ] Do not add wallet signing, private-key or seed-phrase handling, live order submission, or real-money execution.
- [ ] Do not add a live provider, network polling, scraping, or provider credentials before an issue explicitly authorizes that phase and documents terms, rate limits, and data provenance.
- [ ] Preserve event-time and point-in-time semantics; prevent look-ahead, survivorship, and train/test leakage.
- [ ] Treat counterfactual results as estimates with assumptions and uncertainty, not observed outcomes or established trading edge.
- [ ] Keep missing data explicit; never silently replace it with zero.
- [ ] Report negative results and limitations. Never claim tests, data access, or performance results that were not verified.

## Current gate: CTI maintenance

**Phases 1 and 2 are merged, with post-merge audits recorded on PRs #3 and #5; their follow-ups are in Issue #8. Phase 3 is merged in PR #7; its independent implementation review is not recorded. Maintenance PR #9 is open, with CI passing and reviewer approval pending.**

### Scope alignment

- [ ] Owner confirms Phase 1 is limited to token identity, market snapshot, trade/transaction event, and data-quality metadata.
- [ ] Roadmap entities beyond that Phase 1 scope (signals, predictions, decisions, simulated orders, fills, and positions) are explicitly deferred or the issue is updated to include them.
- [ ] Configuration, structured logging, SQLite storage, fixture-based replay, tests, and setup/replay documentation are included only to the extent stated in the approved issue.
- [ ] No live provider, strategy signals, model training, counterfactual market estimates, dashboard, wallet, or execution feature is pulled into Phase 1.

### Data-contract decisions

- [ ] Each contract has a schema version and runtime validation, not only type annotations.
- [ ] Token identity and provider/source identifiers are defined, including whether identifiers are provider-specific or canonical.
- [ ] Snapshot and transaction events have a stable source event ID, or a deterministic fallback identity and collision policy are documented.
- [ ] Numeric values have explicit units and precision rules; prices and quantities are not left ambiguous.
- [ ] Event time and ingestion/observation time are separate, timezone-aware fields normalized to UTC.
- [ ] Required and optional fields are explicit. Missing optional values remain null and carry suitable quality metadata.

### Data-quality and replay decisions

- [ ] Identical duplicate IDs are idempotent; duplicate IDs with different payloads have an explicit conflict policy and never silently overwrite prior data.
- [ ] Malformed records have a documented reject/quarantine and reporting policy.
- [ ] Staleness uses a documented threshold and reference time; deterministic replay does not depend on the machine's current clock.
- [ ] Valid out-of-order arrivals are flagged and handled deterministically.
- [ ] Replay has a total order: event time plus documented stable tie-break fields, independent of insertion order.
- [ ] An as-of replay rule prevents events unavailable at the simulated decision time from appearing in that replay.

### Phase 1 owner approval

- [ ] CTI Reviewer has returned a design review with evidence, findings, acceptance-criteria assessment, and one supported verdict.
- [ ] Owner has resolved or explicitly accepted every blocker/high finding and answered required design questions.
- [ ] Owner has recorded approval of the final scope and semantics in Issue #2.
- [ ] Only after approval, CTI Implementer acknowledges the approved scope and starts implementation on a feature branch.

## Per-issue agent checklist

### Before implementation: CTI Reviewer

- [ ] Read the issue, relevant roadmap section, repository instructions, existing code, and tests.
- [ ] Confirm package boundaries, data contracts, failure behavior, tests, safety rules, and measurable acceptance criteria.
- [ ] Distinguish blockers and defects from questions and optional suggestions; cite files/lines where applicable.
- [ ] Do not edit files or begin implementation.
- [ ] Return the required verdict and wait for owner approval.

### Authorization: Project owner

- [ ] Decide which review findings to resolve, accept, or defer, and record why.
- [ ] Confirm issue scope, non-goals, acceptance criteria, and test expectations.
- [ ] Explicitly authorize implementation in the issue before assigning/launching CTI Implementer.

### Implementation: CTI Implementer

- [ ] Start from the approved base and create a feature branch; do not work directly on `main`.
- [ ] Make only issue-approved changes; ask before changing boundaries or expanding scope.
- [ ] Add deterministic tests for normal, boundary, and failure cases required by the issue.
- [ ] Run relevant checks and record exact commands, results, and checks not run.
- [ ] Inspect the final diff for unrelated files, secrets, unsafe execution paths, and scope creep.
- [ ] Open a PR linked to the issue. Do not self-approve or merge.

### Independent implementation review: CTI Reviewer

- [ ] Inspect the actual PR diff and relevant tests; do not rely only on the PR summary.
- [ ] Check each acceptance criterion and report Pass, Fail, or Not verified with evidence.
- [ ] Check data integrity, determinism, time semantics, safety, and scope as relevant.
- [ ] Report severity, concrete impact, evidence, and required correction for each finding.
- [ ] Do not edit or fix implementation code; re-review revisions independently.

### Merge: Project owner

- [ ] Required checks have passed, or unavailable checks are explicitly accepted with rationale.
- [ ] Blocking/high findings are resolved or explicitly accepted by the owner.
- [ ] PR evidence includes behavior changed, tests run/not run, semantics, limitations, and safety confirmation.
- [ ] Owner merges only after reviewing the diff and evidence; update this checklist and the phase status.

## CTI roadmap tracker

Keep phase status current. A phase is complete only when its acceptance criteria are met and evidence is linked from the issue/PR.

| Phase | Scope summary | Status |
| --- | --- | --- |
| Phase 0 | Baseline, specification, separation of research and CTI tracks | [ ] Not started |
| Phase 1 | Foundation, configuration, contracts, SQLite, deterministic fixture replay | [ ] Merged; post-merge audit recorded; follow-ups in Issue #8 |
| Phase 2 | Market intelligence and token scanner | [ ] Merged; post-merge audit recorded; follow-ups in Issue #8 |
| Phase 3 | Early-entry and momentum strategy baselines | [ ] Merged; independent implementation review not recorded |
| Maintenance | Token metadata history, scanner edge tests, migration hardening, CI | [ ] In progress in Issue #8 |
| Phase 4 | Predictive world-model baselines and evaluation | [ ] Not started |
| Phase 5 | Counterfactual scenario evaluation | [ ] Not started |
| Phase 6 | Decision and risk controls; paper-only execution simulation | [ ] Not started |
| Phase 7 | Learning, memory, audit trail, and evaluation | [ ] Not started |
| Phase 8 | Dashboard and paper-trading integration | [ ] Not started |
| Phase 9 | Hardening, reproducibility, and independent release review | [ ] Not started |

## Phase completion record

For each completed phase, record:

- Issue and PR links:
- Approved scope and any deviations:
- Acceptance criteria evidence:
- Tests/checks run and exact results:
- Tests/checks not run and why:
- Data/model assumptions and known limitations:
- Reviewer findings and owner decisions:
- Confirmation that project guardrails remain satisfied: