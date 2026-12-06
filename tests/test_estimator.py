from counterfactual_wm.dynamics import transition
from counterfactual_wm.estimator import residual_reuse


def test_residual_reuse_exact_when_action_and_disturbance_are_additive():
    state, a, alt, disturbance, horizon = 0.3, 0.7, -0.2, 0.4, 0.1
    observed = transition(state, a, disturbance, horizon, interaction=0.0)
    actual_counterfactual = transition(state, alt, disturbance, horizon, interaction=0.0)
    estimate = residual_reuse(observed, state, a, alt, horizon)
    assert abs(estimate - actual_counterfactual) < 1e-12


def test_residual_reuse_error_is_small_for_short_horizon():
    state, a, alt, disturbance, horizon = 0.3, 0.7, -0.2, 0.4, 0.01
    observed = transition(state, a, disturbance, horizon)
    actual_counterfactual = transition(state, alt, disturbance, horizon)
    estimate = residual_reuse(observed, state, a, alt, horizon)
    assert abs(estimate - actual_counterfactual) < 1e-3
