# Pump.fun Counterfactual Trading Intelligence — Implementation Roadmap

**Status:** Proposed implementation plan  
**Scope:** Research-to-market decision-support system  
**Initial operating mode:** Offline research and paper trading only

## Current delivery status

- **Phase 1:** Foundation merged to `main` by PR #3. A post-merge CTI Reviewer audit is recorded on PR #3; follow-up findings are tracked in Issue #8.
- **Phase 2:** Offline scanner merged to `main` by PR #5. A post-merge CTI Reviewer audit is recorded on PR #5; follow-up findings are tracked in Issue #8.
- **Phase 3:** Rule-based strategy baselines merged to `main` by PR #7. The maintenance issue #8 preserves its thresholds and updates compatibility with timestamped token metadata.
- **Phase 4:** Predictive baseline implementation is in progress on a feature branch under approved Issue #10.
- **Issue #8:** Stable token identity/metadata history, scanner edge coverage, schema migration hardening, CI, and documentation status.

## 1. Mission

Extend this repository from a counterfactual-world-model research prototype into a modular Pump.fun Counterfactual Trading Intelligence (CTI) system.

The CTI system should:
1. Discover and monitor Pump.fun tokens.
2. Evaluate early-entry and momentum opportunities.
3. Represent the current market state and forecast possible future states.
4. Compare alternative decisions (enter now, wait, enter on confirmation/pullback, exit, hold, or reject).
5. Apply explicit risk controls and simulate trades.
6. Record predictions and outcomes so performance and model quality can be evaluated over time.

This roadmap expands the original six-module CTI concept while preserving the repository's separate research track.

## 2. Two tracks — keep their claims separate

### Track A: Counterfactual world-model research

Continue the existing paper-reproduction work:
- establish ground-truth synthetic environments;
- compare direct prediction with residual reuse;
- test assumptions and failure modes;
- evaluate model misspecification, disturbances, action size, and discontinuities;
- explore JEPA-style representations only after simpler baselines are understood.

**Research acceptance rule:** report measured results, including negative results. Do not claim reproduction or success until experiments have actually run and results are checked in.

### Track B: Pump.fun CTI application

Build market-data and decision-support modules that can use the research core where appropriate.

**Transfer acceptance rule:** success in a synthetic physical system is not evidence of trading alpha. Market transfer is a separate hypothesis and must be tested against financial baselines with realistic costs, point-in-time data, and out-of-sample evaluation.

## 3. Target architecture

| Module | Responsibility | Main outputs |
|---|---|---|
| M1 — Market Intelligence | Ingest, validate, normalize, and analyze token/market events | Timestamped market state and quality flags |
| M2 — Strategy Engine | Generate early-entry and momentum signals independently | Candidate opportunities with reasons and scores |
| M3 — Predictive World Model | Forecast state changes under specified actions | Forecast distributions, uncertainty, model version |
| M4 — Counterfactual Engine | Compare alternative actions and document assumptions | Scenario outcomes, uncertainty, comparison |
| M5 — Decision & Risk Engine | Apply eligibility, exposure, liquidity, and loss constraints | Approve, reject, or abstain with reasons |
| M6 — Learning & Memory | Store decisions, predictions, outcomes, and model evaluations | Auditable history and evaluation reports |
| Paper Trading | Simulate orders and positions with realistic execution assumptions | Positions, fills, fees, slippage, P&L |
| Dashboard | Expose scanner, scenarios, risk, and performance | Human-readable monitoring interface |

Modules should communicate through documented data contracts. Keep data ingestion, strategy logic, prediction, counterfactual estimation, risk, and execution simulation independently testable.

## 4. Implementation phases and acceptance criteria

### Phase 0 — Repository baseline and specification

**Tasks**
- Preserve the existing paper-reproduction code and tests.
- Treat this roadmap as the application-track specification.
- Record module boundaries, event schemas, configuration conventions, and safety constraints.
- Create issues for each phase and keep work small enough to review.

**Acceptance**
- The research track and CTI application track are clearly separated in documentation and package structure.
- Every future implementation issue has scope, acceptance criteria, tests, and non-goals.

### Phase 1 — Foundation, configuration, and data contracts

**Tasks**
- Establish a consistent Python package layout and configuration loading.
- Add structured logging, error handling, and environment-based secrets configuration.
- Define canonical entities: token, market snapshot, trade/transaction event, wallet/participant observation where lawful and available, signal, prediction, decision, simulated order, fill, and position.
- Require UTC event timestamps, source identifiers, schema versions, and data-quality metadata.
- Add SQLite persistence and repository interfaces so a later database can replace SQLite.
- Add fixture-based tests and deterministic replay from stored events.
- Document approved data providers, rate limits, terms, and known gaps before wiring live collection.

**Acceptance**
- A fixture dataset can be ingested, validated, stored, and replayed deterministically.
- Invalid, missing, duplicate, stale, and out-of-order events are detected and recorded.
- No API keys or secrets are committed.

### Phase 2 — Market intelligence and token scanner

**Tasks**
- Implement provider adapters behind a common interface.
- Discover tokens and collect timestamped snapshots/events.
- Calculate price/market-cap proxies only when their definitions and source fields are explicit.
- Track volume, liquidity, transaction activity, buyer/seller activity, holder concentration, and token lifecycle/bonding-curve fields when available from a reliable source.
- Add stale-data detection, missing-field handling, source health, and suspicious-activity flags.
- Keep raw source payloads (or reproducible references) separate from normalized features.
- Build a scanner that ranks candidates transparently and explains each score.

**Acceptance**
- Scanner output is reproducible from stored data.
- Each feature has a definition, timestamp semantics, source, and missing-data behavior.
- Ranking does not use information that would not have been available at the decision timestamp.
- Data-quality warnings are visible; missing data is never silently treated as zero.

### Phase 3 — Strategy Engine: early entry and momentum

**Tasks**
- Implement Early Entry and Momentum as separate strategy modules.
- Make thresholds and parameters configurable and versioned.
- Define entry, exit, invalidation, cooldown, and abstention rules.
- Return structured signals with feature values and human-readable reasons.
- Establish simple rule-based baselines before adding learned strategies.
- Evaluate both strategies separately and together.

**Acceptance**
- Unit tests cover signal boundaries and missing/stale data.
- Historical replay produces timestamped signals without look-ahead leakage.
- Reports include trade frequency, win/loss distribution, drawdown, exposure, and costs—not just gross return.

### Phase 4 — Predictive World Model

**Tasks**
- Define a market-state representation and action vocabulary (enter, wait, scale/size choice, exit, hold, reject).
- Build simple forecasting baselines first (persistence, rolling/statistical baselines, then conventional ML).
- Predict distributions or intervals where possible, not only point estimates.
- Track calibration, uncertainty, regime sensitivity, and model/data versions.
- Use time-ordered train/validation/test splits and walk-forward evaluation.
- Keep JEPA-style encoders as an experiment behind a stable interface; do not require them for the first CTI prototype.

**Acceptance**
- Model beats or meaningfully complements declared baselines on a held-out, time-ordered evaluation.
- Calibration and uncertainty are reported.
- Reproduction commands, configs, and metrics are saved.
- No model is called predictive merely because it fits training data.

### Phase 5 — Counterfactual Engine

**Tasks**
- Define counterfactual scenarios for each supported decision point: enter now, wait, wait for confirmation, wait for pullback, exit, hold, or reject.
- First implement replay/simulation-based scenario evaluation with clearly stated assumptions.
- Add residual reuse as one candidate estimator, not the default truth.
- Compare residual reuse with direct prediction, historical analogues, and simulator-based ground truth where available.
- Identify when the same-disturbance assumption is implausible in markets (e.g., an order changes liquidity, price impact, participant behavior, or subsequent events).
- Represent uncertainty, unsupported scenarios, and abstention explicitly.
- Prevent counterfactual outputs from being presented as observed facts.

**Acceptance**
- Every scenario records factual context, alternative action, estimator, assumptions, model version, uncertainty, and later outcome if observable.
- Evaluations compare against baselines and include failure cases.
- If a counterfactual is not identifiable or supported by data, the engine says so rather than fabricating precision.

### Phase 6 — Decision and Risk Engine

**Tasks**
- Separate opportunity scoring from permission to take risk.
- Define configurable limits for position size, exposure, liquidity, concentration, drawdown, and data freshness.
- Account for fees, slippage, spread, latency, failed/partial fills, and price impact in simulation.
- Add explicit reject and abstain states.
- Record the reason for every approval, rejection, and abstention.
- Keep execution interfaces paper-only; no wallet signing or live order submission.

**Acceptance**
- Risk rules are unit-tested, deterministic, and applied after strategy/model outputs.
- Simulated orders cannot exceed configured limits.
- Stress tests cover thin liquidity, sudden price moves, stale feeds, and execution failure.
- No real-money execution path is present in this phase.

### Phase 7 — Learning, memory, and evaluation

**Tasks**
- Persist every candidate, signal, decision, counterfactual, prediction, simulated order, fill, and outcome.
- Join predictions to outcomes using explicit horizons and event-time rules.
- Measure forecast error, calibration, strategy performance, risk-adjusted performance, and data coverage.
- Track model, feature, strategy, and configuration versions.
- Add drift/regime monitoring and evaluation reports.
- Require reviewed, reproducible evidence before promoting a model or strategy version.

**Acceptance**
- An audit trail can reconstruct why a historical recommendation was made.
- Evaluation can distinguish unavailable outcomes from negative outcomes.
- Model changes are compared against a frozen baseline on held-out periods.
- No silent online self-modification of production decision rules.

### Phase 8 — Dashboard and paper-trading integration

**Tasks**
- Build a Streamlit dashboard for scanner, early-entry, momentum, forecasts, counterfactual scenarios, risk, paper positions, and performance.
- Show data freshness, source health, model version, and warnings prominently.
- Add replay controls and links from dashboard decisions to their underlying records.
- Support export of experiment and paper-trading results.

**Acceptance**
- A user can trace a candidate from discovery through signal, prediction, decision, simulated execution, and outcome.
- Dashboard values reconcile with persisted records.
- Paper-trading mode is clearly labeled and cannot submit live transactions.

### Phase 9 — Hardening and release gate

**Tasks**
- Run full unit, integration, and regression suites.
- Add dependency/security checks and secret scanning.
- Document setup, data sources, known limitations, and recovery procedures.
- Run a paper-trading observation period with frozen strategy/model versions.
- Review results independently before considering any expanded scope.

**Acceptance**
- Reproducible setup and test instructions pass in a clean environment.
- No unresolved critical/high-severity review findings.
- Paper-trading results include costs, drawdowns, failure cases, and out-of-sample periods.
- Any future live-execution proposal requires a separate design, threat model, approval, and implementation plan; it is not authorized by this roadmap.

## 5. Suggested package layout

```text
src/cti/
  config/
  data/
    providers/
    schemas/
    storage/
    replay/
  market_intelligence/
  strategies/
    early_entry/
    momentum/
  world_model/
  counterfactual/
  decision/
  risk/
  paper_trading/
  learning/
  evaluation/
  dashboard/
tests/
  unit/
  integration/
  fixtures/
experiments/
  configs/
  reports/
docs/
  CTI_IMPLEMENTATION_ROADMAP.md
  AGENT_WORKFLOW.md
  data_sources.md
  architecture.md
  decisions/
```

Do not move or rename the existing `counterfactual_wm` research package as part of the first CTI milestone. Keep it stable while the application track is introduced.

## 6. Prioritization

Recommended order:
1. Complete and verify M1/M2 research-core reproduction work already in progress.
2. Implement CTI Phase 1 foundation and data contracts.
3. Implement CTI Phase 2 scanner and deterministic replay.
4. Implement CTI Phase 3 two baseline strategies.
5. Implement CTI Phase 4 baseline forecasts.
6. Implement CTI Phase 5 scenario engine and evaluate residual reuse as an experiment.
7. Add risk controls and paper trading before dashboard polish.
8. Add learning/evaluation and dashboard integration.
9. Harden and independently review the complete workflow.

The research and CTI tracks may progress in parallel only when their interfaces and acceptance criteria are explicit.

## 7. Global non-negotiable rules

- No real-money trading, wallet signing, or live transaction execution in the initial system.
- No claims of profitability or predictive edge without reproducible out-of-sample evidence.
- No look-ahead leakage or survivorship bias hidden in evaluation.
- Include transaction costs, slippage, liquidity, latency, and failed fills in paper-trading evaluation.
- Preserve raw data provenance and point-in-time semantics.
- Every recommendation must be explainable and auditable.
- The system must be allowed to abstain.
- Reviewer findings must be resolved or explicitly accepted by the project owner before merge.
