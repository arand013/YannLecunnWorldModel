from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from cti.errors import DuplicateRecordConflict, MissingTokenIdentity
from cti.schemas import DataQualityCode, MarketSnapshot, TokenIdentity, TradeEvent
from cti.storage.sqlite import SQLiteRepository

BASE_TIME = datetime(2026, 1, 1, tzinfo=timezone.utc)


def make_repository(tmp_path, stale_after_seconds=300):
    return SQLiteRepository(tmp_path / "cti.sqlite3", stale_after_seconds)


def make_token(source_id="fixture"):
    return TokenIdentity(
        source_id=source_id,
        chain_id="solana",
        address="token-1",
        first_seen_at=BASE_TIME,
        observed_at=BASE_TIME,
    )


def make_snapshot(event_id, event_time, observed_at=None, **overrides):
    values = {
        "source_id": "fixture",
        "source_event_id": event_id,
        "chain_id": "solana",
        "token_address": "token-1",
        "event_time": event_time,
        "observed_at": observed_at or event_time,
        "price_usd": Decimal("1.25"),
        "liquidity_usd": Decimal("50"),
    }
    return MarketSnapshot(**(values | overrides))


def make_trade(event_id, event_time, observed_at=None):
    return TradeEvent(
        source_id="fixture",
        source_event_id=event_id,
        transaction_id=f"tx-{event_id}",
        chain_id="solana",
        token_address="token-1",
        event_time=event_time,
        observed_at=observed_at or event_time,
        side="buy",
        quantity_tokens=Decimal("4"),
        price_usd=Decimal("0.25"),
        notional_usd=Decimal("1"),
    )


def test_token_snapshot_and_trade_round_trip(tmp_path):
    repository = make_repository(tmp_path)
    token = make_token()
    snapshot = make_snapshot("snapshot-1", BASE_TIME)
    trade = make_trade("trade-1", BASE_TIME + timedelta(seconds=1))

    assert repository.store_token(token)
    assert repository.store_snapshot(snapshot)
    assert repository.store_trade_event(trade)

    assert repository.get_token("fixture", "solana", "token-1") == token
    stored_snapshot = repository.get_snapshot("fixture", "snapshot-1")
    stored_trade = repository.get_trade_event("fixture", "trade-1")
    assert stored_snapshot.price_usd == Decimal("1.25")
    assert stored_trade.quantity_tokens == Decimal("4")


def test_identical_duplicate_is_idempotent_and_conflict_is_rejected(tmp_path):
    repository = make_repository(tmp_path)
    repository.store_token(make_token())
    snapshot = make_snapshot("snapshot-1", BASE_TIME)

    assert repository.store_snapshot(snapshot)
    assert not repository.store_snapshot(snapshot)
    with pytest.raises(DuplicateRecordConflict):
        repository.store_snapshot(snapshot.model_copy(update={"price_usd": Decimal("2")}))


def test_source_event_id_conflicts_across_record_types(tmp_path):
    repository = make_repository(tmp_path)
    repository.store_token(make_token())
    repository.store_snapshot(make_snapshot("shared-id", BASE_TIME))

    with pytest.raises(DuplicateRecordConflict):
        repository.store_trade_event(make_trade("shared-id", BASE_TIME))


def test_event_requires_matching_token_identity(tmp_path):
    repository = make_repository(tmp_path)

    with pytest.raises(MissingTokenIdentity):
        repository.store_snapshot(make_snapshot("snapshot-1", BASE_TIME))


def test_stale_missing_and_out_of_order_quality_are_recorded(tmp_path):
    repository = make_repository(tmp_path, stale_after_seconds=30)
    repository.store_token(make_token())
    repository.store_snapshot(make_snapshot("newer", BASE_TIME + timedelta(seconds=60)))
    late = make_snapshot(
        "older",
        BASE_TIME,
        observed_at=BASE_TIME + timedelta(seconds=90),
        price_usd=None,
        liquidity_usd=None,
    )

    assert repository.store_snapshot(late)
    stored = repository.get_snapshot("fixture", "older")
    issue_codes = {issue.code for issue in stored.data_quality.issues}
    assert stored.data_quality.missing_fields == [
        "liquidity_usd", "market_cap_usd", "price_usd", "volume_24h_usd"
    ]
    assert DataQualityCode.STALE in issue_codes
    assert DataQualityCode.OUT_OF_ORDER in issue_codes


def test_replay_is_event_time_ordered_with_stable_ties_and_as_of_cutoff(tmp_path):
    repository = make_repository(tmp_path)
    repository.store_token(make_token())
    late_observed = BASE_TIME + timedelta(seconds=10)
    repository.store_trade_event(make_trade("z-trade", BASE_TIME + timedelta(seconds=2)))
    repository.store_snapshot(make_snapshot("b-snapshot", BASE_TIME + timedelta(seconds=1)))
    repository.store_snapshot(make_snapshot("a-snapshot", BASE_TIME + timedelta(seconds=1)))
    repository.store_trade_event(make_trade("late-trade", BASE_TIME + timedelta(seconds=1), late_observed))

    events = repository.list_events()
    event_keys = [(event.event_time, event.source_event_id) for event in events]
    assert event_keys == [
        (BASE_TIME + timedelta(seconds=1), "a-snapshot"),
        (BASE_TIME + timedelta(seconds=1), "b-snapshot"),
        (BASE_TIME + timedelta(seconds=1), "late-trade"),
        (BASE_TIME + timedelta(seconds=2), "z-trade"),
    ]
    assert [event.source_event_id for event in repository.list_events(as_of=BASE_TIME + timedelta(seconds=5))] == [
        "a-snapshot", "b-snapshot", "z-trade"
    ]


def test_invalid_input_is_audited_without_storing_raw_record(tmp_path):
    repository = make_repository(tmp_path)
    raw_record = '{"source_id":"fixture","bad":"input"}'

    repository.record_ingest_error("fixture", BASE_TIME, "schema_error", "required field missing", raw_record)

    assert repository.count_ingest_errors() == 1
    with repository._connect() as connection:
        row = connection.execute("SELECT message, payload_hash FROM ingest_errors").fetchone()
    assert row["message"] == "required field missing"
    assert row["payload_hash"]
    assert raw_record not in row["payload_hash"]