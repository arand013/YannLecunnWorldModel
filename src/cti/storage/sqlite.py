"""SQLite repository with idempotent ingestion and deterministic event reads."""

import hashlib
import json
import logging
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator, TypeVar

from pydantic import BaseModel

from cti.errors import DuplicateRecordConflict, MissingTokenIdentity, PersistenceError
from cti.schemas import (
    DataQualityCode,
    DataQualityMetadata,
    MarketSnapshot,
    QualityIssue,
    TokenIdentity,
    TradeEvent,
)

logger = logging.getLogger("cti.storage")
RecordT = TypeVar("RecordT", bound=BaseModel)


def _format_timestamp(value: datetime) -> str:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("timestamp must be timezone-aware")
    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _serialize(record: BaseModel) -> str:
    return json.dumps(record.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))


def _payload_hash(payload: str) -> str:
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _parse_utc(value: str) -> datetime:
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=timezone.utc)


class SQLiteRepository:
    """Persist versioned CTI records in a local SQLite database."""

    def __init__(self, database_path: str | Path, stale_after_seconds: float = 300.0):
        if stale_after_seconds <= 0:
            raise ValueError("stale_after_seconds must be positive")
        self.database_path = Path(database_path)
        self.stale_after_seconds = stale_after_seconds
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        self.initialize()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.database_path, timeout=5.0)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 5000")
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def initialize(self) -> None:
        try:
            with self._connect() as connection:
                version = connection.execute("PRAGMA user_version").fetchone()[0]
                if version > 1:
                    raise PersistenceError(f"database schema version {version} is newer than supported version 1")
                connection.executescript(
                    """
                    CREATE TABLE IF NOT EXISTS tokens (
                        source_id TEXT NOT NULL,
                        chain_id TEXT NOT NULL,
                        address TEXT NOT NULL,
                        payload_hash TEXT NOT NULL,
                        payload TEXT NOT NULL,
                        PRIMARY KEY (source_id, chain_id, address)
                    );
                    CREATE TABLE IF NOT EXISTS market_snapshots (
                        source_id TEXT NOT NULL,
                        source_event_id TEXT NOT NULL,
                        chain_id TEXT NOT NULL,
                        token_address TEXT NOT NULL,
                        event_time TEXT NOT NULL,
                        observed_at TEXT NOT NULL,
                        payload_hash TEXT NOT NULL,
                        payload TEXT NOT NULL,
                        PRIMARY KEY (source_id, source_event_id),
                        FOREIGN KEY (source_id, chain_id, token_address)
                            REFERENCES tokens (source_id, chain_id, address)
                    );
                    CREATE INDEX IF NOT EXISTS market_snapshots_order
                        ON market_snapshots (event_time, source_id, source_event_id);
                    CREATE TABLE IF NOT EXISTS trade_events (
                        source_id TEXT NOT NULL,
                        source_event_id TEXT NOT NULL,
                        chain_id TEXT NOT NULL,
                        token_address TEXT NOT NULL,
                        event_time TEXT NOT NULL,
                        observed_at TEXT NOT NULL,
                        payload_hash TEXT NOT NULL,
                        payload TEXT NOT NULL,
                        PRIMARY KEY (source_id, source_event_id),
                        FOREIGN KEY (source_id, chain_id, token_address)
                            REFERENCES tokens (source_id, chain_id, address)
                    );
                    CREATE INDEX IF NOT EXISTS trade_events_order
                        ON trade_events (event_time, source_id, source_event_id);
                    CREATE TABLE IF NOT EXISTS ingest_errors (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        source_id TEXT NOT NULL,
                        observed_at TEXT NOT NULL,
                        error_code TEXT NOT NULL,
                        message TEXT NOT NULL,
                        payload_hash TEXT NOT NULL
                    );
                    PRAGMA user_version = 1;
                    """
                )
        except sqlite3.Error as exc:
            logger.exception("CTI database initialization failed", extra={"event": "database_init_failed"})
            raise PersistenceError("could not initialize CTI database") from exc

    def store_token(self, token: TokenIdentity) -> bool:
        payload = _serialize(token)
        digest = _payload_hash(payload)
        try:
            with self._connect() as connection:
                existing = connection.execute(
                    "SELECT payload_hash FROM tokens WHERE source_id = ? AND chain_id = ? AND address = ?",
                    (token.source_id, token.chain_id, token.address),
                ).fetchone()
                if existing:
                    if existing["payload_hash"] == digest:
                        return False
                    raise DuplicateRecordConflict("token identity was re-ingested with different content")
                connection.execute(
                    "INSERT INTO tokens VALUES (?, ?, ?, ?, ?)",
                    (token.source_id, token.chain_id, token.address, digest, payload),
                )
            return True
        except sqlite3.Error as exc:
            logger.exception("CTI token persistence failed", extra={"event": "token_store_failed", "source_id": token.source_id})
            raise PersistenceError("could not persist token identity") from exc

    def store_snapshot(self, snapshot: MarketSnapshot) -> bool:
        return self._store_event(snapshot, "market_snapshots", MarketSnapshot)

    def store_trade_event(self, event: TradeEvent) -> bool:
        return self._store_event(event, "trade_events", TradeEvent)

    def _store_event(self, record: MarketSnapshot | TradeEvent, table: str, model: type[RecordT]) -> bool:
        original_payload = _serialize(record)
        digest = _payload_hash(original_payload)
        try:
            with self._connect() as connection:
                existing = connection.execute(
                    """SELECT payload_hash FROM market_snapshots
                       WHERE source_id = ? AND source_event_id = ?
                       UNION ALL
                       SELECT payload_hash FROM trade_events
                       WHERE source_id = ? AND source_event_id = ?""",
                    (record.source_id, record.source_event_id, record.source_id, record.source_event_id),
                ).fetchone()
                if existing:
                    if existing["payload_hash"] == digest:
                        return False
                    raise DuplicateRecordConflict("source event ID was re-ingested with different content")

                token = connection.execute(
                    "SELECT 1 FROM tokens WHERE source_id = ? AND chain_id = ? AND address = ?",
                    (record.source_id, record.chain_id, record.token_address),
                ).fetchone()
                if not token:
                    raise MissingTokenIdentity("store token identity before storing its events")

                stored_record = self._annotate_quality(connection, record, table)
                payload = _serialize(stored_record)
                connection.execute(
                    f"""INSERT INTO {table}
                        (source_id, source_event_id, chain_id, token_address, event_time,
                         observed_at, payload_hash, payload)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        record.source_id,
                        record.source_event_id,
                        record.chain_id,
                        record.token_address,
                        _format_timestamp(record.event_time),
                        _format_timestamp(record.observed_at),
                        digest,
                        payload,
                    ),
                )
            return True
        except (DuplicateRecordConflict, MissingTokenIdentity):
            raise
        except sqlite3.Error as exc:
            logger.exception(
                "CTI event persistence failed",
                extra={"event": "event_store_failed", "source_id": record.source_id, "record_id": record.source_event_id},
            )
            raise PersistenceError("could not persist CTI event") from exc

    def _annotate_quality(
        self,
        connection: sqlite3.Connection,
        record: MarketSnapshot | TradeEvent,
        table: str,
    ) -> MarketSnapshot | TradeEvent:
        optional_fields = (
            ("price_usd", "market_cap_usd", "liquidity_usd", "volume_24h_usd")
            if isinstance(record, MarketSnapshot)
            else ("price_usd", "notional_usd")
        )
        missing_fields = sorted(set(record.data_quality.missing_fields).union(
            field for field in optional_fields if getattr(record, field) is None
        ))
        issues = list(record.data_quality.issues)
        existing_codes = {issue.code for issue in issues}

        age_seconds = (record.observed_at - record.event_time).total_seconds()
        if age_seconds > self.stale_after_seconds and DataQualityCode.STALE not in existing_codes:
            issues.append(QualityIssue(
                code=DataQualityCode.STALE,
                message=f"event age {age_seconds:.3f}s exceeds {self.stale_after_seconds:.3f}s",
            ))

        latest = connection.execute(
            f"""SELECT MAX(event_time) FROM (
                    SELECT event_time FROM market_snapshots WHERE source_id = ?
                    UNION ALL
                    SELECT event_time FROM trade_events WHERE source_id = ?
                )""",
            (record.source_id, record.source_id),
        ).fetchone()[0]
        if latest and _format_timestamp(record.event_time) < latest and DataQualityCode.OUT_OF_ORDER not in existing_codes:
            issues.append(QualityIssue(
                code=DataQualityCode.OUT_OF_ORDER,
                message="event time precedes a previously ingested event from this source",
            ))

        quality = DataQualityMetadata(missing_fields=missing_fields, issues=issues)
        return record.model_copy(update={"data_quality": quality})

    def get_token(self, source_id: str, chain_id: str, address: str) -> TokenIdentity | None:
        row = self._get_payload(
            "SELECT payload FROM tokens WHERE source_id = ? AND chain_id = ? AND address = ?",
            (source_id, chain_id, address),
        )
        return TokenIdentity.model_validate_json(row["payload"]) if row else None

    def list_tokens(self) -> list[TokenIdentity]:
        try:
            with self._connect() as connection:
                rows = connection.execute(
                    "SELECT payload FROM tokens ORDER BY source_id, chain_id, address"
                ).fetchall()
        except sqlite3.Error as exc:
            logger.exception("CTI token listing failed", extra={"event": "token_list_failed"})
            raise PersistenceError("could not list CTI token identities") from exc
        return [TokenIdentity.model_validate_json(row["payload"]) for row in rows]

    def get_snapshot(self, source_id: str, source_event_id: str) -> MarketSnapshot | None:
        row = self._get_payload(
            "SELECT payload FROM market_snapshots WHERE source_id = ? AND source_event_id = ?",
            (source_id, source_event_id),
        )
        return MarketSnapshot.model_validate_json(row["payload"]) if row else None

    def get_trade_event(self, source_id: str, source_event_id: str) -> TradeEvent | None:
        row = self._get_payload(
            "SELECT payload FROM trade_events WHERE source_id = ? AND source_event_id = ?",
            (source_id, source_event_id),
        )
        return TradeEvent.model_validate_json(row["payload"]) if row else None

    def _get_payload(self, query: str, parameters: tuple[str, ...]) -> sqlite3.Row | None:
        try:
            with self._connect() as connection:
                return connection.execute(query, parameters).fetchone()
        except sqlite3.Error as exc:
            logger.exception("CTI record retrieval failed", extra={"event": "record_read_failed"})
            raise PersistenceError("could not retrieve CTI record") from exc

    def list_events(self, as_of: datetime | None = None) -> list[MarketSnapshot | TradeEvent]:
        cutoff = _format_timestamp(as_of) if as_of is not None else None
        query = """SELECT 'snapshot' AS record_type, source_id, source_event_id, event_time, observed_at, payload
                   FROM market_snapshots
                   UNION ALL
               SELECT 'trade' AS record_type, source_id, source_event_id, event_time, observed_at, payload
                   FROM trade_events"""
        parameters: tuple[str, ...] = ()
        if cutoff is not None:
            query = f"SELECT * FROM ({query}) WHERE event_time <= ? AND observed_at <= ?"
            observed_cutoff = cutoff
            parameters = (cutoff, observed_cutoff)
        query += " ORDER BY event_time, source_id, source_event_id, record_type"
        try:
            with self._connect() as connection:
                rows = connection.execute(query, parameters).fetchall()
        except sqlite3.Error as exc:
            logger.exception("CTI replay query failed", extra={"event": "replay_read_failed"})
            raise PersistenceError("could not read CTI replay events") from exc

        events: list[MarketSnapshot | TradeEvent] = []
        for row in rows:
            model = MarketSnapshot if row["record_type"] == "snapshot" else TradeEvent
            events.append(model.model_validate_json(row["payload"]))
        return events

    def record_ingest_error(
        self,
        source_id: str,
        observed_at: datetime,
        error_code: str,
        message: str,
        raw_record: str,
    ) -> None:
        digest = _payload_hash(raw_record)
        try:
            with self._connect() as connection:
                connection.execute(
                    "INSERT INTO ingest_errors (source_id, observed_at, error_code, message, payload_hash) VALUES (?, ?, ?, ?, ?)",
                    (source_id, _format_timestamp(observed_at), error_code, message, digest),
                )
        except sqlite3.Error as exc:
            logger.exception("CTI ingestion error could not be recorded", extra={"event": "ingest_error_store_failed", "source_id": source_id})
            raise PersistenceError("could not record CTI ingestion error") from exc
        logger.warning(
            "CTI input rejected",
            extra={"event": "input_rejected", "source_id": source_id, "error_code": error_code},
        )

    def count_ingest_errors(self) -> int:
        row = self._get_payload("SELECT COUNT(*) AS count FROM ingest_errors", ())
        return int(row["count"])