# CTI Phase 2: Offline Market Scanner

Phase 2 begins with a fixture-backed, descriptive scanner over the Phase 1 records. It makes no network requests and emits no strategy signals or trading recommendations. A later provider integration requires a separate approved scope, provider terms, rate limits, provenance rules, and known-gap documentation.

## Input and coverage

`MarketDataSource` defines the scanner input interface. `SQLiteMarketDataSource` reads persisted Phase 1 records; `FixtureMarketDataSource` ingests the JSONL fixture idempotently and reads it through SQLite.

Each source needs an explicit `CoverageWindow` with `available_from` and `complete_through`. These are owner/source assertions about the interval covered, not values inferred from the first and last observed trades. If the declared interval does not cover the requested trade window, trade counts and scores are `null`, not zero. A complete window with no trades has a count and score of zero.

The scanner only considers token identities with a metadata observation available by the decision time, and market events whose event and observation times are both at or before that time. The latest source-specific metadata observation is selected by observation time and source event ID; name, symbol, its observation timestamp, missing fields, and quality warnings remain visible. The latest eligible market snapshot is selected by event time with source event ID as a stable tie-break.

## Features and ranking

For each token, output includes latest snapshot price, market-cap proxy, liquidity, 24-hour volume, event and observation timestamps for the selected snapshot and trade, snapshot age, and buy/sell/total trade counts in the configured event-time window. Missing values remain `null`; stale snapshots and incomplete coverage carry explicit warnings.

The default window is 300 seconds. `activity_score` is the count of observed buy and sell events in that complete window. This is a descriptive activity ranking, not a strategy signal or assessment of expected return. Candidates with incomplete window coverage or a stale/missing latest snapshot are unranked (`activity_score: null`). Sort order is score descending, known liquidity before missing liquidity and then liquidity descending, followed by source ID, chain ID, and token address ascending. Each row explains its score or why it is unranked.

## Run a fixture scan

Install the project and development dependencies, then run:

```bash
PYTHONPATH=src python -m cti.market_intelligence \
  --fixture tests/fixtures/cti_market_events.jsonl \
  --database results/cti.sqlite3 \
  --source-id fixture \
  --coverage-start 2026-01-01T00:00:00Z \
  --coverage-through 2026-01-01T00:00:03Z \
  --as-of 2026-01-01T00:00:03Z \
  --trade-window-seconds 3
```

The coverage arguments declare the fixture's complete interval. Choose values that match the actual dataset; do not extend coverage to make a score appear complete. Run the full test suite with `PYTHONPATH=src python -m pytest`.

No live provider, network access, strategy signal, predictive model, counterfactual estimate, wallet, or execution interface is included.