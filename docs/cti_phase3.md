# CTI Phase 3: Rule-Based Strategy Baselines

Phase 3 adds two separate, deterministic signal baselines. They are research outputs, not trading instructions. All defaults are configurable and are starting assumptions for synthetic evaluation; they are not validated market thresholds.

## Starter thresholds

The default early-entry rule requires a token age of at most 600 seconds, liquidity of at least USD 10,000, at least 5 trades in the trailing 60 seconds, buy-side trade-count share of at least 0.60, and features no older than 30 seconds.

The default momentum rule requires at least a 5 percent return over 300 seconds, at least 10 trades in that window, liquidity of at least USD 10,000, a complete price/trade coverage window, and features no older than 30 seconds.

Each strategy emits `enter`, `reject`, or `abstain` with the strategy/config version, decision time, input feature values and timestamps, and reasons. Missing or stale required data and incomplete coverage produce abstention; they do not become zero-valued signals.

## Evaluation-only ledger

The virtual ledger is isolated from strategy signals. It uses at most one long position per token and strategy, a configurable USD 100 notional, no scaling or shorting, an 8 percent adverse-move stop, a 600-second maximum hold, and a 60-second cooldown. Values are configurable.

The signal is calculated using only data available at its decision time. Evaluation references the first eligible snapshot strictly after the signal. If there is no eligible entry or exit snapshot, the ledger records the missing outcome and does not invent a fill. Cost sensitivity defaults to 0, 200, and 500 basis points round trip; these are synthetic scenarios, not claims about actual venue fees or slippage.

The report includes combined and per-strategy signal counts, win/loss/breakeven counts, average net win/loss, costs, and exposure. Reported exposure is the sum of virtual position-seconds. Drawdown is the worst completed-position loss, not portfolio drawdown; this minimal ledger has no capital-allocation or overlapping-position constraints.

## Run a deterministic fixture replay

```bash
PYTHONPATH=src python -m cti.strategies \
  --fixture tests/fixtures/cti_strategy_events.jsonl \
  --database results/cti-strategy.sqlite3 \
  --source-id fixture \
  --coverage-start 2026-01-01T00:00:00Z \
  --coverage-through 2026-01-01T00:10:15Z \
  --decision-time 2026-01-01T00:09:55Z \
  --early-max-token-age-seconds 600 \
  --early-trade-window-seconds 60 \
  --early-min-trades 5 \
  --early-min-buy-share 0.60 \
  --momentum-lookback-seconds 300 \
  --momentum-min-return-pct 5 \
  --momentum-min-trades 10 \
  --round-trip-cost-bps 0,200,500
```

Repeat `--decision-time` to evaluate multiple timestamps from the same fixture. `--coverage-start` and `--coverage-through` must describe the fixture's actual complete interval; do not extend coverage to force a signal. Run tests with `PYTHONPATH=src python -m pytest`.

No live provider, network access, wallet, order submission, or real-money behavior is included.