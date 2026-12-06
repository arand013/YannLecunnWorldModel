import hashlib
import json
import sqlite3
from datetime import datetime, timezone
from decimal import Decimal

import pytest
from pydantic import ValidationError

from cti.errors import DuplicateRecordConflict
from cti.schemas import MarketSnapshot, TokenIdentity, TokenMetadataObservation, TradeEvent
from cti.storage.sqlite import SQLiteRepository

BASE_TIME = datetime(2026, 1, 1, tzinfo=timezone.utc)


def _legacy_payload(token_payload):
    return json.dumps(token_payload, sort_keys=True, separators=(",", ":"))


def _legacy_database(path, token_payload):
    connection = sqlite3.connect(path)
    connection.executescript(
        """
        CREATE TABLE tokens (
            source_id TEXT NOT NULL, chain_id TEXT NOT NULL, address TEXT NOT NULL,
            payload_hash TEXT NOT NULL, payload TEXT NOT NULL,
            PRIMARY KEY (source_id, chain_id, address)
        );
        CREATE TABLE market_snapshots (
            source_id TEXT NOT NULL, source_event_id TEXT NOT NULL,
            chain_id TEXT NOT NULL, token_address TEXT NOT NULL,
            event_time TEXT NOT NULL, observed_at TEXT NOT NULL,
            payload_hash TEXT NOT NULL, payload TEXT NOT NULL,
            PRIMARY KEY (source_id, source_event_id),
            FOREIGN KEY (source_id, chain_id, token_address)
                REFERENCES tokens (source_id, chain_id, address)
        );
        CREATE TABLE trade_events (
            source_id TEXT NOT NULL, source_event_id TEXT NOT NULL,
            chain_id TEXT NOT NULL, token_address TEXT NOT NULL,
            event_time TEXT NOT NULL, observed_at TEXT NOT NULL,
            payload_hash TEXT NOT NULL, payload TEXT NOT NULL,
            PRIMARY KEY (source_id, source_event_id),
            FOREIGN KEY (source_id, chain_id, token_address)
                REFERENCES tokens (source_id, chain_id, address)
        );
        CREATE TABLE ingest_errors (
            id INTEGER PRIMARY KEY AUTOINCREMENT, source_id TEXT NOT NULL,
            observed_at TEXT NOT NULL, error_code TEXT NOT NULL,
            message TEXT NOT NULL, payload_hash TEXT NOT NULL
        );
        CREATE INDEX market_snapshots_order ON market_snapshots (event_time, source_id, source_event_id);
        CREATE INDEX trade_events_order ON trade_events (event_time, source_id, source_event_id);
        PRAGMA user_version = 1;
        """
    )
    payload = _legacy_payload(token_payload)
    connection.execute(
        "INSERT INTO tokens VALUES (?, ?, ?, ?, ?)",
        (token_payload["source_id"], token_payload["chain_id"], token_payload["address"], "legacy-hash", payload),
    )
    connection.commit()
    connection.close()


def _legacy_token_payload():
    return {
        "schema_version": "1.0",
        "source_id": "fixture",
        "chain_id": "solana",
        "address": "token-1",
        "first_seen_at": "2026-01-01T00:00:00Z",
        "observed_at": "2026-01-01T00:00:01Z",
        "name": "Old Name",
        "symbol": "OLD",
        "data_quality": {"missing_fields": [], "issues": []},
    }


def _model_payload(record):
    return json.dumps(record.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))


def test_metadata_changes_append_and_query_as_of_without_changing_identity(tmp_path):
    repository = SQLiteRepository(tmp_path / "metadata.sqlite3")
    token = TokenIdentity(source_id="fixture", chain_id="solana", address="token-1", first_seen_at=BASE_TIME)
    repository.store_token(token)
    repository.store_token_metadata(TokenMetadataObservation(
        source_id="fixture", source_event_id="meta-old", chain_id="solana",
        token_address="token-1", observed_at=BASE_TIME, name="Old Name", symbol="OLD",
    ))
    repository.store_token_metadata(TokenMetadataObservation(
        source_id="fixture", source_event_id="meta-new", chain_id="solana",
        token_address="token-1", observed_at=BASE_TIME.replace(second=10), name="New Name", symbol="NEW",
    ))

    assert repository.store_token(token) is False
    assert repository.get_token("fixture", "solana", "token-1") == token
    assert repository.get_token_metadata("fixture", "solana", "token-1", BASE_TIME).name == "Old Name"
    assert repository.get_token_metadata("fixture", "solana", "token-1").name == "New Name"
    assert len(repository.list_token_metadata(as_of=BASE_TIME.replace(second=5))) == 1
    assert len(repository.list_token_metadata()) == 2


def test_metadata_event_id_is_idempotent_and_conflicts_are_rejected(tmp_path):
    repository = SQLiteRepository(tmp_path / "metadata.sqlite3")
    repository.store_token(TokenIdentity(source_id="fixture", chain_id="solana", address="token-1", first_seen_at=BASE_TIME))
    observation = TokenMetadataObservation(
        source_id="fixture", source_event_id="meta-1", chain_id="solana",
        token_address="token-1", observed_at=BASE_TIME, name="Name", symbol="SYM",
    )

    assert repository.store_token_metadata(observation)
    assert not repository.store_token_metadata(observation)
    with pytest.raises(DuplicateRecordConflict):
        repository.store_token_metadata(observation.model_copy(update={"name": "Changed"}))


def test_v1_database_migrates_identity_metadata_and_events_without_loss(tmp_path):
    database = tmp_path / "legacy.sqlite3"
    legacy_token = _legacy_token_payload()
    _legacy_database(database, legacy_token)
    connection = sqlite3.connect(database)
    snapshot = MarketSnapshot(
        source_id="fixture", source_event_id="snapshot-1", chain_id="solana",
        token_address="token-1", event_time=BASE_TIME, observed_at=BASE_TIME,
        price_usd=Decimal("1.25"),
    )
    trade = TradeEvent(
        source_id="fixture", source_event_id="trade-1", transaction_id="tx-1",
        chain_id="solana", token_address="token-1", event_time=BASE_TIME,
        observed_at=BASE_TIME, side="buy", quantity_tokens=Decimal("2"),
    )
    for table, record in (("market_snapshots", snapshot), ("trade_events", trade)):
        data = record.model_dump(mode="json")
        connection.execute(
            f"INSERT INTO {table} VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                data["source_id"], data["source_event_id"], data["chain_id"],
                data["token_address"], data["event_time"], data["observed_at"],
                "legacy-hash", _model_payload(record),
            ),
        )
    connection.commit()
    connection.close()

    repository = SQLiteRepository(database)

    assert repository.get_token("fixture", "solana", "token-1") == TokenIdentity(
        source_id="fixture", chain_id="solana", address="token-1", first_seen_at=BASE_TIME
    )
    migrated_metadata = repository.get_token_metadata("fixture", "solana", "token-1")
    assert migrated_metadata.name == "Old Name"
    assert migrated_metadata.symbol == "OLD"
    assert repository.get_snapshot("fixture", "snapshot-1").price_usd == Decimal("1.25")
    assert repository.get_trade_event("fixture", "trade-1").transaction_id == "tx-1"
    with repository._connect() as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 2
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []


def test_failed_v1_migration_rolls_back_and_can_be_retried(tmp_path):
    database = tmp_path / "legacy-bad.sqlite3"
    invalid_legacy_token = _legacy_token_payload()
    invalid_legacy_token["observed_at"] = "2026-01-01T00:00:01"
    _legacy_database(database, invalid_legacy_token)

    with pytest.raises((KeyError, ValidationError)):
        SQLiteRepository(database)

    connection = sqlite3.connect(database)
    assert connection.execute("PRAGMA user_version").fetchone()[0] == 1
    assert "payload" in {row[1] for row in connection.execute("PRAGMA table_info(tokens)")}
    assert connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'token_metadata_observations'"
    ).fetchone() is None
    connection.execute("DELETE FROM tokens")
    payload = _legacy_payload(_legacy_token_payload())
    connection.execute(
        "INSERT INTO tokens VALUES (?, ?, ?, ?, ?)",
        ("fixture", "solana", "token-1", hashlib.sha256(payload.encode()).hexdigest(), payload),
    )
    connection.commit()
    connection.close()

    repository = SQLiteRepository(database)

    assert repository.get_token_metadata("fixture", "solana", "token-1").name == "Old Name"
    with repository._connect() as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 2
