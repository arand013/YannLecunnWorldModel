"""Deterministic JSONL fixture ingestion and offline event replay."""

import argparse
import json
import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Sequence

from pydantic import ValidationError

from cti.config import CTIConfig
from cti.errors import CTIError
from cti.logging import configure_logging
from cti.schemas import MarketSnapshot, TokenIdentity, TokenMetadataObservation, TradeEvent
from cti.storage.sqlite import SQLiteRepository

logger = logging.getLogger("cti.replay")
_RECORD_TYPES = {
    "token": TokenIdentity,
    "token_metadata": TokenMetadataObservation,
    "market_snapshot": MarketSnapshot,
    "trade_event": TradeEvent,
}


@dataclass(frozen=True)
class FixtureSummary:
    accepted: int
    duplicates: int
    rejected: int


def ingest_fixture(
    fixture_path: str | Path,
    repository: SQLiteRepository,
    rejected_at: datetime | None = None,
) -> FixtureSummary:
    """Ingest versioned JSONL records; audit invalid lines without storing raw data."""
    rejection_time = rejected_at or datetime.now(timezone.utc)
    accepted = duplicates = rejected = 0

    with Path(fixture_path).open(encoding="utf-8") as fixture:
        for line_number, raw_line in enumerate(fixture, start=1):
            if not raw_line.strip():
                continue
            source_id = "unknown"
            error_code = "invalid_record"
            try:
                envelope = json.loads(raw_line)
                if not isinstance(envelope, dict) or not isinstance(envelope.get("record"), dict):
                    error_code = "invalid_envelope"
                    raise ValueError("fixture line must contain a record object")
                record_data = envelope["record"]
                raw_source_id = record_data.get("source_id", "unknown")
                source_id = raw_source_id if isinstance(raw_source_id, str) else "unknown"
                record_type = envelope.get("record_type")
                model = _RECORD_TYPES.get(record_type)
                if model is None:
                    error_code = "unsupported_record_type"
                    raise ValueError("unsupported fixture record type")
                record = model.model_validate(record_data)

                if isinstance(record, TokenIdentity):
                    inserted = repository.store_token(record)
                elif isinstance(record, TokenMetadataObservation):
                    inserted = repository.store_token_metadata(record)
                elif isinstance(record, MarketSnapshot):
                    inserted = repository.store_snapshot(record)
                else:
                    inserted = repository.store_trade_event(record)
                if inserted:
                    accepted += 1
                else:
                    duplicates += 1
            except json.JSONDecodeError:
                error_code = "invalid_json"
                rejected += 1
            except KeyError:
                error_code = "missing_envelope_field"
                rejected += 1
            except (TypeError, ValidationError, ValueError):
                if error_code == "invalid_record":
                    error_code = "schema_validation_error"
                rejected += 1
            except CTIError as exc:
                error_code = type(exc).__name__
                rejected += 1
                logger.warning(
                    "CTI fixture record rejected",
                    extra={"event": "fixture_record_rejected", "source_id": source_id, "error_code": error_code},
                )
                message = str(exc)
                repository.record_ingest_error(
                    source_id, rejection_time, error_code, message, raw_line.rstrip("\n")
                )
                continue

            if error_code != "invalid_record":
                message = f"fixture line {line_number} failed validation"
                repository.record_ingest_error(
                    source_id, rejection_time, error_code, message, raw_line.rstrip("\n")
                )
                logger.warning(
                    "CTI fixture record rejected",
                    extra={"event": "fixture_record_rejected", "source_id": source_id, "error_code": error_code},
                )

    return FixtureSummary(accepted, duplicates, rejected)


def replay_events(repository: SQLiteRepository, as_of: datetime | None = None):
    """Return stored events in deterministic event-time order."""
    return repository.list_events(as_of=as_of)


def _parse_timestamp(value: str | None) -> datetime | None:
    if value is None:
        return None
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise argparse.ArgumentTypeError("--as-of must include a timezone")
    return parsed.astimezone(timezone.utc)


def main(argv: Sequence[str] | None = None) -> int:
    config = CTIConfig.from_env()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixture", required=True, help="JSONL fixture file")
    parser.add_argument("--database", default=str(config.database_path))
    parser.add_argument("--as-of", type=_parse_timestamp, help="timezone-aware replay cutoff")
    args = parser.parse_args(argv)

    configure_logging(config.log_level)
    repository = SQLiteRepository(args.database, config.stale_after_seconds)
    summary = ingest_fixture(args.fixture, repository)
    print(json.dumps({"ingestion": summary.__dict__}, sort_keys=True))
    for event in replay_events(repository, args.as_of):
        print(event.model_dump_json())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())