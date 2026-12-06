"""Run a seeded comparison of direct prediction and residual reuse."""

import csv
import random
from pathlib import Path

from counterfactual_wm.dynamics import transition
from counterfactual_wm.estimator import direct_prediction, residual_reuse


def main() -> None:
    rng = random.Random(7)
    output = Path("results/toy_results.csv")
    output.parent.mkdir(parents=True, exist_ok=True)
    rows = []
    for horizon in (0.05, 0.1, 0.2, 0.4):
        direct_sq, reuse_sq = [], []
        for _ in range(1000):
            state = rng.uniform(-1.0, 1.0)
            factual_action = rng.uniform(-1.0, 1.0)
            alternative_action = rng.uniform(-1.0, 1.0)
            disturbance = rng.uniform(-1.0, 1.0)
            observed = transition(state, factual_action, disturbance, horizon)
            truth = transition(state, alternative_action, disturbance, horizon)
            direct = direct_prediction(state, alternative_action, horizon)
            reuse = residual_reuse(observed, state, factual_action, alternative_action, horizon)
            direct_sq.append((direct - truth) ** 2)
            reuse_sq.append((reuse - truth) ** 2)
        direct_rmse = (sum(direct_sq) / len(direct_sq)) ** 0.5
        reuse_rmse = (sum(reuse_sq) / len(reuse_sq)) ** 0.5
        rows.append({"horizon": horizon, "direct_rmse": direct_rmse, "residual_reuse_rmse": reuse_rmse})
        print(f"h={horizon:.2f} | direct RMSE={direct_rmse:.6f} | residual-reuse RMSE={reuse_rmse:.6f}")
    with output.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
    print(f"Saved {output}")


if __name__ == "__main__":
    main()
