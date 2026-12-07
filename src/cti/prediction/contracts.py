"""Typed contracts for offline Phase 4 forecast baselines."""

from datetime import datetime, timezone
from decimal import Decimal
from enum import StrEnum
import hashlib
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ForecastState(StrEnum):
    PREDICT = "predict"
    ABSTAIN = "abstain"


class ForecastConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    config_version: Literal["1.0"] = "1.0"
    horizon_ms: int = Field(default=300000, gt=0)
    lookback_snapshots: int = Field(default=3, gt=0)
    max_feature_age_seconds: int = Field(default=300, gt=0)

    @property
    def fingerprint(self) -> str:
        payload = self.model_dump_json(include={"horizon_ms", "lookback_snapshots", "max_feature_age_seconds"})
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:12]


class ForecastResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal["1.0"] = "1.0"
    model_name: str = Field(min_length=1)
    model_version: str = Field(min_length=1)
    config_version: str = Field(min_length=1)
    feature_version: str = Field(default="market-snapshot-price-v1", min_length=1)
    source_id: str = Field(min_length=1)
    chain_id: str = Field(min_length=1)
    token_address: str = Field(min_length=1)
    prediction_origin: datetime
    horizon_ms: int = Field(gt=0)
    state: ForecastState
    point_estimate: Decimal | None = None
    interval_low: Decimal | None = None
    interval_high: Decimal | None = None
    reason_codes: list[str] = Field(min_length=1)

    @field_validator("prediction_origin")
    @classmethod
    def normalize_origin(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("prediction_origin must be timezone-aware")
        return value.astimezone(timezone.utc)
