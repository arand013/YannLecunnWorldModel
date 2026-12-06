# Repository-wide coding instructions

- Follow `docs/CTI_IMPLEMENTATION_ROADMAP.md` for the Pump.fun application track and `PROJECT_PLAN.md` for the counterfactual research track.
- Keep the research core (`counterfactual_wm`) separate from the CTI application package (`cti`).
- Read `docs/AGENT_WORKFLOW.md` and follow the independent reviewer/implementer process.
- Work only from an approved issue with explicit acceptance criteria.
- Use small feature branches and pull requests; do not commit directly to the default branch.
- Add deterministic tests and report exact test commands and results. Never claim unrun tests passed.
- Preserve data provenance, UTC timestamps, point-in-time correctness, and explicit missing/stale-data handling.
- Prevent look-ahead leakage, survivorship bias, and train/test contamination.
- Treat counterfactual outputs as estimates with explicit assumptions and uncertainty.
- Treat residual reuse as a research hypothesis in financial markets, not an established source of trading edge.
- Paper trading and offline research only. Do not implement wallet signing, private-key handling, live order execution, or real-money automation.
- Never commit secrets, credentials, API keys, private keys, seed phrases, or local environment files.
