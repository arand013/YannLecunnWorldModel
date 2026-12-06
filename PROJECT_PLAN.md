# Project Plan

## Mission

Build a clear, testable implementation of the counterfactual world-model method in *Counterfactual World Models: JEPAs That Reason About “What If”* (Balestriero, LeCun, Varaku; arXiv:2611.24778).

The work is staged: understand the mathematics, implement a minimal baseline, test the paper's assumptions and failure modes, then explore a decision-support application. The initial goal is scientific understanding and reproducibility—not a profitable trading system.

## Related application-track plan

The separate Pump.fun CTI application roadmap is maintained in [docs/CTI_IMPLEMENTATION_ROADMAP.md](docs/CTI_IMPLEMENTATION_ROADMAP.md). The independent reviewer/implementer process is documented in [docs/AGENT_WORKFLOW.md](docs/AGENT_WORKFLOW.md). Keep the research track and market application track separate; success in synthetic research does not establish trading performance.

## Research question

Can an observed factual outcome, corrected by the world model's predicted action difference, estimate what would have happened under an alternative action while retaining the same event-specific disturbance?

Core rule:

\[
\hat z_{t+1}(a') = z_{t+1} + \mu(z_t,a') - \mu(z_t,a_t).
\]

Definitions:
- \(z_t\): current state or latent representation.
- \(a_t\): factual action.
- \(a'\): counterfactual/alternative action.
- \(z_{t+1}\): observed factual next state.
- \(\mu(z_t,a)\): world model prediction for action \(a\).
- \(\hat z_{t+1}(a')\): estimated next state under the alternative action.

Intuition: preserve the realized outcome (including the disturbance that actually occurred), then adjust it by the model's predicted difference between actions.

## Scope and guardrails

1. Start with low-dimensional synthetic dynamics where the ground-truth counterfactual can be computed.
2. Compare ordinary factual prediction with residual-reuse counterfactual prediction.
3. Measure error across transition duration, disturbance magnitude, model error, and action size.
4. Explicitly test failure cases: discontinuities/contact events, coordinate folds, and disturbances that scale the action.
5. Keep experiments deterministic where possible, seeded, logged, and reproducible.
6. Do not claim that the method works universally. Record assumptions and negative results.
7. Any market application is initially offline/backtesting/paper-trading only. No real-money execution or autonomous wallet actions.

## Proposed architecture

### Research core
- **Dynamics/environment:** generates states, actions, and hidden disturbances.
- **World model:** learns or supplies \(\mu(z_t,a)\).
- **Counterfactual estimator:** computes residual reuse.
- **Baselines:** factual predictor and simple alternative-action predictor.
- **Evaluator:** compares predictions against simulator ground truth.
- **Experiment runner:** configurations, seeds, metrics, and saved results.

### Later application track: market decision support
The earlier concept is to study Pump.fun early-entry and momentum strategies. If the research core proves useful, investigate six separated modules:
1. Market intelligence and data ingestion.
2. Strategy definitions (early-entry and momentum).
3. Predictive world model.
4. Counterfactual engine (“what if this entry/exit/hold decision had been different?”).
5. Decision and risk controls.
6. Learning, evaluation, and experiment memory.

The CTI reviewer/implementer handoff is documented in [docs/AGENT_WORKFLOW.md](docs/AGENT_WORKFLOW.md). Track project scope and approvals in [docs/CTI_PROJECT_CHECKLIST.md](docs/CTI_PROJECT_CHECKLIST.md); the market track remains offline/backtesting/paper-trading only.

Market data is not equivalent to a smooth physical system: liquidity, slippage, adversarial behavior, regime changes, and discontinuous events may violate the paper's assumptions. Treat any market transfer as a hypothesis to test, not an assumed result.

## Milestones

### M0 — Repository and research notes
- [x] Create repository README.
- [ ] Add paper notes and a glossary.
- [ ] Record paper claims, assumptions, and limitations separately.

### M1 — Minimal mathematical reproduction
- [ ] Implement a simple 1D/2D environment with controllable action and hidden disturbance.
- [ ] Implement a known ground-truth transition function.
- [ ] Implement a basic learned or oracle action predictor \(\mu\).
- [ ] Implement residual-reuse counterfactual estimator.
- [ ] Add unit tests for the equation and edge cases.

**Acceptance:** a single command runs a seeded experiment and reports factual and counterfactual errors.

### M2 — Reproduce and stress-test
- [ ] Compare baseline vs residual reuse over multiple seeds.
- [ ] Sweep transition horizon and disturbance variance.
- [ ] Test model misspecification and out-of-distribution actions.
- [ ] Add discontinuity/contact and action-scaled-disturbance scenarios.
- [ ] Plot error and document when the method succeeds/fails.

**Acceptance:** results are saved with configs and metrics; conclusions are supported by measured results.

### M3 — Representation learning / JEPA extension
- [ ] Define a latent-state interface.
- [ ] Evaluate a compact encoder before attempting large vision models.
- [ ] Explore a JEPA-style predictor only after the low-dimensional reproduction is reliable.
- [ ] Keep representation quality and counterfactual quality as separate metrics.

**Acceptance:** a documented experiment demonstrates the added value (or lack of value) of the learned representation.

### M4 — Decision-support prototype
- [ ] Build an offline event dataset and replay interface.
- [ ] Define counterfactual questions for alternative actions.
- [ ] Add uncertainty estimates and abstention when assumptions are weak.
- [ ] If exploring market data, model fees, liquidity, slippage, latency, and survivorship/data-quality issues.
- [ ] Paper-trade only; no real-money automation.

**Acceptance:** reproducible evaluation against simple baselines, with risk and failure reporting.

### M5 — Dashboard and ongoing research
- [ ] Streamlit dashboard for runs, metrics, and scenario comparisons.
- [ ] Experiment registry and model/data versioning.
- [ ] Clear documentation for reproducing each result.

## Initial technology choices

- Python 3.11+
- NumPy and pandas for data and numerical experiments
- scikit-learn for simple baselines
- PyTorch for neural predictors/representations when needed
- matplotlib for plots
- pytest for tests
- SQLite for lightweight experiment metadata
- Streamlit for a later dashboard

Keep the first prototype lightweight; do not introduce GPU-heavy dependencies before they are needed.

## Initial repository structure

```
.
├── README.md
├── PROJECT_PLAN.md
├── requirements.txt
├── pyproject.toml
├── docs/
│   ├── paper_notes.md
│   └── glossary.md
├── src/
│   └── counterfactual_wm/
│       ├── __init__.py
│       ├── dynamics.py
│       ├── world_model.py
│       ├── estimator.py
│       └── evaluation.py
├── experiments/
│   └── configs/
├── tests/
└── results/
```

## First implementation task

Implement a one-dimensional smooth system with independent action and disturbance terms. Generate factual transitions, then compare:
- the world model's direct prediction under the alternative action; and
- residual reuse using the observed factual outcome.

Store per-seed RMSE and a small CSV/plot. Then introduce a deliberately action-scaled disturbance as a negative control.

## Decision log

- Keep research reproduction separate from the later market application.
- Prefer interpretable toy experiments before image-based JEPA training.
- Do not equate paper results on physical simulators with evidence of trading alpha.
- No live trading or real-money automation in the initial project.
