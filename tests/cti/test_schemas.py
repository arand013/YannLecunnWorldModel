from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from pydantic import ValidationError

from cti.schemas import DataQualityCode, DataQualityMetadata, MarketSnapshot, QualityIssue


def make_snapshot(**overrides):
    values = {
        "source_id": "fixture",
        "source_event_id": "snapshot-1",
        "chain_id": "solana",
        "token_address": "token-1",
        "event_time": datetime(2026, 1, 1, tzinfo=timezone.utc),
        "observed_at": datetime(2026, 1, 1, 0, 0, 1, tzinfo=timezone.utc),
        "price_usd": Decimal("0.125"),
    }
    return MarketSnapshot(**(values | overrides))


def test_schema_version_and_timestamp_normalization():
    offset = timezone(timedelta(hours=2))
    snapshot = make_snapshot(event_time=datetime(2026, 1, 1, 2, tzinfo=offset))

    assert snapshot.schema_version == "1.0"
    assert snapshot.event_time == datetime(2026, 1, 1, 0, tzinfo=timezone.utc)


def test_naive_timestamp_is_rejected():
    with pytest.raises(ValidationError, match="timezone-aware"):
        make_snapshot(event_time=datetime(2026, 1, 1))


def test_missing_optional_market_value_stays_missing():
    snapshot = make_snapshot(price_usd=None)

    assert snapshot.price_usd is None
    assert snapshot.model_dump(mode="json")["price_usd"] is None


def test_data_quality_metadata_records_missing_and_stale_fields():
    quality = DataQualityMetadata(
        missing_fields=["price_usd"],
        issues=[QualityIssue(code=DataQualityCode.STALE, message="older than configured limit")],
    )

    assert quality.missing_fields == ["price_usd"]
    assert quality.issues[0].code is DataQualityCode.STALE


def test_unknown_fields_and_invalid_price_are_rejected():
    with pytest.raises(ValidationError):
        make_snapshot(extra_field="not allowed")
    with pytest.raises(ValidationError):
        make_snapshot(price_usd=Decimal("0"))