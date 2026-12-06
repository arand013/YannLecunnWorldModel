# Paper Notes: Counterfactual World Models

**Paper:** Randall Balestriero, Yann LeCun, Kerda Varaku, “Counterfactual World Models: JEPAs That Reason About ‘What If’” (18 Nov 2026), [arXiv:2611.24778](https://arxiv.org/abs/2611.24778).

## The problem

A world model predicts outcomes from observed states and actions, but the environment also contains hidden disturbances. After seeing what actually happened, we may want to ask: what would a different action have produced during that same event, under the same hidden disturbance?

That is not the same as asking for the average outcome of the alternative action. The counterfactual must preserve the particular event's disturbance.

## Main proposal: residual reuse

Let \(\mu(z_t,a)\) predict the next representation/state from current state and action. For factual action \(a_t\), observed outcome \(z_{t+1}\), and alternative action \(a'\), estimate:

\[
\hat z_{t+1}(a') = z_{t+1} + \mu(z_t,a') - \mu(z_t,a_t).
\]

The observed factual outcome anchors the estimate. The difference between the two model predictions adjusts that anchor for the changed action.

## Why the assumptions matter

The paper's theoretical argument relies on action and disturbance acting as separate forces in sufficiently smooth dynamics. Their interaction over a short transition is second-order in time. This makes the action-difference correction useful while the observed outcome retains the realized disturbance.

The paper reports an \(O(h^2)\) counterfactual-error bound under its stated conditions, and matching lower-bound results for the studied setting. It also identifies failure regimes, including discontinuities, coordinate folds, and disturbances that scale the command.

## Reported empirical results

The abstract reports counterfactual \(R^2\) improvements from 38–46% to 86–96% on four rendered simulators using the same world models, and 90–94% on an underwater-vehicle task with more factual data. Results across additional frozen encoders are also reported. These are paper-specific experimental results, not guarantees for other domains.

## What JEPA contributes

JEPA means Joint Embedding Predictive Architecture. Rather than requiring a model to reconstruct every pixel, a JEPA-style system predicts a representation of a future observation. In this paper, the counterfactual correction operates on the predicted representation/state.

## Our implementation questions

1. Can we reproduce the residual-reuse equation in a transparent synthetic system?
2. How does error change with transition duration and disturbance strength?
3. What happens when the predictor is misspecified?
4. How do discontinuities and action-dependent disturbances break the approximation?
5. Can any of these assumptions reasonably transfer to market data? This must be tested rather than presumed.

## Important distinction

This repository is an independent educational reproduction. It does not claim to reproduce the paper's vision encoders or all simulator experiments at the outset. We will start with a controlled low-dimensional test and add complexity only after validating it.
