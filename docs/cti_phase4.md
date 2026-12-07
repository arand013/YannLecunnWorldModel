# Phase 4: Predictive Baselines

## Scope

Phase 4 starts with a source-scoped next-snapshot `price_usd` target. The default
forecast horizon is 300000 ms (5 minutes). Persistence and rolling mean baselines
are evaluated independently over synthetic, deterministic snapshots.

## Reproduction

```bash
PYTHONPATH=src .venv/bin/python -m pytest -q tests/cti/test_prediction.py
PYTHONPATH=src .venv/bin/python -m pytest -q
```

## Synthetic metric example

The horizon test uses snapshots at minutes 0 (`10`), 1 (`20`), and 3 (`30`) with a
60-second horizon. The persistence baseline has MAE `10`, RMSE `10`, emitted
predictions `3`, and interval coverage `0`. The rolling mean baseline has MAE
`15`, emitted predictions `2`, and interval coverage `0`.

These are deterministic fixture diagnostics only. They do not establish market
predictive edge, profitability, or calibrated probability intervals.

## Limitations

- Walk-forward evaluation uses adjacent eligible source-scoped snapshots.
- Rolling intervals are an expanded heuristic (`mean ± observed spread`) and are
  not calibrated probability intervals.
- Conventional ML, calibration, outcome persistence, and later targets remain
  deferred.
- Missing, stale, and duplicate observations are reported or abstained explicitly.
