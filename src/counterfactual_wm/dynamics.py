"""Synthetic dynamics for testing residual reuse."""


def transition(state: float, action: float, disturbance: float, horizon: float, interaction: float = 1.0) -> float:
    """Smooth toy dynamics with a small action-disturbance interaction.

    x' = x + h(a + d) + interaction * h^2 * a * d

    The final term is deliberately second-order in the horizon. Setting
    interaction=0 gives fully separable additive action and disturbance.
    """
    h = horizon
    return state + h * (action + disturbance) + interaction * (h ** 2) * action * disturbance


def factual_predictor(state: float, action: float, horizon: float) -> float:
    """Simple predictor that models the action effect, not hidden disturbance."""
    return state + horizon * action
