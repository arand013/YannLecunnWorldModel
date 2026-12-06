"""Counterfactual residual-reuse estimator."""

from .dynamics import factual_predictor


def residual_reuse(observed_next_state: float, state: float, factual_action: float,
                   alternative_action: float, horizon: float) -> float:
    """Estimate alternative-action outcome by reusing the factual residual."""
    return (observed_next_state
            + factual_predictor(state, alternative_action, horizon)
            - factual_predictor(state, factual_action, horizon))


def direct_prediction(state: float, alternative_action: float, horizon: float) -> float:
    """Baseline: predict the alternative outcome without using the observation."""
    return factual_predictor(state, alternative_action, horizon)
