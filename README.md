# Counterfactual World Models — Research & Implementation

This repository studies and implements the ideas in **“Counterfactual World Models: JEPAs That Reason About ‘What If’”** by Randall Balestriero, Yann LeCun, and Kerda Varaku (arXiv:2611.24778, 18 Nov 2026).

## Goal

Turn the paper into an understandable, reproducible Python project. First reproduce the core counterfactual residual-reuse idea in a controlled environment; then evaluate its assumptions, failure cases, and usefulness for sequential decision-making.

A later application track will explore market simulation and decision support (including Pump.fun early-entry and momentum strategies). This is a research and paper-trading project—not a promise of trading performance or an initial real-money trading bot.

## Core idea

Given an observed factual transition and a world-model predictor \(\mu\), estimate the next latent state under an alternative action:

\[
\hat z_{t+1}(a') = z_{t+1} + \mu(z_t,a') - \mu(z_t,a_t).
\]

The actual outcome \(z_{t+1}\) carries event-specific disturbance information. The model's predicted difference between the alternative and factual actions is reused as a correction.

## Repository map

- [PROJECT_PLAN.md](PROJECT_PLAN.md) — milestones, architecture, and acceptance criteria.
- [docs/paper_notes.md](docs/paper_notes.md) — plain-language paper notes and assumptions.
- [src/](src/) — implementation (to be added).
- [tests/](tests/) — unit and regression tests (to be added).
- [experiments/](experiments/) — reproducible experiments (to be added).

## Getting started

The initial commit establishes the research plan and documentation. Implementation dependencies and runnable examples will be added in the first engineering milestone.

## Primary reference

- Paper: https://arxiv.org/abs/2611.24778
- Authors' project code/demo are linked from the paper; this repository is an independent learning and reproduction effort.
