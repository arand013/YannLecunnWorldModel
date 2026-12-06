"""Versioned records for offline CTI ingestion and replay."""

from datetime import datetime, timezone
from decimal import Decimal
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class DataQualityCode(StrEnum):
    MISSING_FIELD = "missing_field"
    STALE = "stale"
    OUT_OF_ORDER = "out_of_order"


class QualityIssue(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    code: DataQualityCode
    message: str = Field(min_length=1)


class DataQualityMetadata(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    missing_fields: list[str] = Field(default_factory=list)
    issues: list[QualityIssue] = Field(default_factory=list)


class VersionedRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal["1.0"] = "1.0"

    @field_validator("event_time", "observed_at", "first_seen_at", check_fields=False)
    @classmethod
    def normalize_timestamp(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("timestamp must be timezone-aware")
        return value.astimezone(timezone.utc)


class TokenIdentity(VersionedRecord):
    source_id: str = Field(min_length=1)
    chain_id: str = Field(min_length=1)
    address: str = Field(min_length=1)
    first_seen_at: datetime


class TokenMetadataObservation(VersionedRecord):
    source_id: str = Field(min_length=1)
    source_event_id: str = Field(min_length=1)
    chain_id: str = Field(min_length=1)
    token_address: str = Field(min_length=1)
    observed_at: datetime
    name: str | None = None
    symbol: str | None = None
    data_quality: DataQualityMetadata = Field(default_factory=DataQualityMetadata)


class MarketSnapshot(VersionedRecord):
    source_id: str = Field(min_length=1)
    source_event_id: str = Field(min_length=1)
    chain_id: str = Field(min_length=1)
    token_address: str = Field(min_length=1)
    event_time: datetime
    observed_at: datetime
    price_usd: Decimal | None = Field(default=None, gt=0)
    market_cap_usd: Decimal | None = Field(default=None, ge=0)
    liquidity_usd: Decimal | None = Field(default=None, ge=0)
    volume_24h_usd: Decimal | None = Field(default=None, ge=0)
    data_quality: DataQualityMetadata = Field(default_factory=DataQualityMetadata)


class TradeEvent(VersionedRecord):
    source_id: str = Field(min_length=1)
    source_event_id: str = Field(min_length=1)
    transaction_id: str = Field(min_length=1)
    chain_id: str = Field(min_length=1)
    token_address: str = Field(min_length=1)
    event_time: datetime
    observed_at: datetime
    side: Literal["buy", "sell"]
    quantity_tokens: Decimal = Field(gt=0)
    price_usd: Decimal | None = Field(default=None, gt=0)
    notional_usd: Decimal | None = Field(default=None, ge=0)
    data_quality: DataQualityMetadata = Field(default_factory=DataQualityMetadata)