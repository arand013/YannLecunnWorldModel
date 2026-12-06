# CTI Phase 1: Local Fixture Replay

Phase 1 adds an offline CTI package alongside `counterfactual_wm`. It does not connect to a provider, fetch market data, rank tokens, train models, or execute trades.

## Records and provenance

The versioned Pydantic contracts are `TokenIdentity`, `TokenMetadataObservation`, `MarketSnapshot`, `TradeEvent`, and `DataQualityMetadata`. Each record rejects unknown fields. Timestamps must include a timezone and are normalized to UTC. Prices and quantities use `Decimal`; USD and token units are named in the field.

Stable token identities are scoped by `(source_id, chain_id, address)` and contain `first_seen_at`. Names and symbols are not identity fields: each source-specific `TokenMetadataObservation` has its own source event ID and observation timestamp, so renames are retained without changing token identity. Events are keyed by `(source_id, source_event_id)` and require a matching token identity for the same source. Snapshot and trade records preserve event time separately from observation/ingestion time.

Optional market values remain `null` and their field names are recorded in `data_quality.missing_fields`. Stale records and out-of-order arrivals are retained with quality issues. Staleness uses `CTI_STALE_AFTER_SECONDS` relative to the record's observation time. Out-of-order means an event time is earlier than a previously ingested event from the same source.

Identical event IDs and content are idempotent. Reusing an event ID with changed content raises `DuplicateRecordConflict`; existing data is not overwritten. Malformed fixture lines are rejected and recorded in SQLite with an error code, message, and SHA-256 digest. The raw rejected line is not persisted.

## Storage and replay

`SQLiteRepository` initializes a versioned schema and stores stable tokens, token metadata observations, snapshots, trades, and rejected-input metadata in separate tables. Existing schema-version-1 databases migrate transactionally and preserve their first name/symbol as an initial metadata observation. Foreign keys require token identities before observations and events. Persistence failures raise `PersistenceError` and are logged as JSON records.

Replay order is `(event_time, source_id, source_event_id, record_type)`, independent of insertion order. An `as_of` replay includes an event only when both its event time and observation time are at or before the cutoff, preventing late-arriving or future-dated data from leaking into an earlier view.

## Setup and run

Install the project and development dependencies:

```bash
python -m pip install -e '.[dev]'
```

Run the deterministic fixture into a local SQLite database:

```bash
PYTHONPATH=src python -m cti.replay \
  --fixture tests/fixtures/cti_market_events.jsonl \
  --database results/cti.sqlite3 \
  --as-of 2026-01-01T00:00:03Z
```

Run the test suite:

```bash
PYTHONPATH=src python -m pytest
```

Configuration is environment-based and has offline-safe defaults:

- `CTI_DATABASE_PATH`: defaults to `results/cti.sqlite3`.
- `CTI_STALE_AFTER_SECONDS`: defaults to `300` and must be positive.
- `CTI_LOG_LEVEL`: defaults to `INFO`.

No credentials or provider settings are used in this phase. Fixture rejection timestamps default to the current UTC time; callers that need reproducible rejected-input audit timestamps can pass `rejected_at` to `ingest_fixture`.