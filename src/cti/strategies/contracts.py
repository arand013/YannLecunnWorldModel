"""Versioned strategy parameters and signals for offline evaluation."""

from datetime import datetime, timezone
from decimal import Decimal
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class SignalState(StrEnum):
    ENTER = "enter"
    REJECT = "reject"
    ABSTAIN = "abstain"


class StrategyConfigBase(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    config_version: Literal["1.0"] = "1.0"
    max_feature_age_seconds: int = Field(default=30, gt=0)
    min_liquidity_usd: Decimal = Field(default=Decimal("10000"), gt=0)


class EarlyEntryConfig(StrategyConfigBase):
    strategy_version: str = "early-entry-v1"
    max_token_age_seconds: int = Field(default=600, gt=0)
    trade_window_seconds: int = Field(default=60, gt=0)
    min_trades: int = Field(default=5, gt=0)
    min_buy_share: Decimal = Field(default=Decimal("0.60"), ge=0, le=1)


class MomentumConfig(StrategyConfigBase):
    strategy_version: str = "momentum-v1"
    lookback_seconds: int = Field(default=300, gt=0)
    min_return_pct: Decimal = Field(default=Decimal("5"), ge=0)
    min_trades: int = Field(default=10, gt=0)


class StrategySignal(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal["1.0"] = "1.0"
    strategy_name: Literal["early_entry", "momentum"]
    strategy_version: str = Field(min_length=1)
    config_version: str = Field(min_length=1)
    source_id: str = Field(min_length=1)
    chain_id: str = Field(min_length=1)
    token_address: str = Field(min_length=1)
    decision_time: datetime
    state: SignalState
    reason_codes: list[str] = Field(min_length=1)
    reasons: list[str] = Field(min_length=1)
    feature_values: dict[str, Decimal | int | float | str | bool | None]
    feature_timestamps: dict[str, datetime | None]

    @field_validator("decision_time")
    @classmethod
    def normalize_decision_time(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("decision_time must be timezone-aware")
        return value.astimezone(timezone.utc)

    @field_validator("feature_timestamps")
    @classmethod
    def normalize_feature_timestamps(
        cls, values: dict[str, datetime | None]
    ) -> dict[str, datetime | None]:
        normalized: dict[str, datetime | None] = {}
        for name, value in values.items():
            if value is not None and (value.tzinfo is None or value.utcoffset() is None):
                raise ValueError(f"feature timestamp {name} must be timezone-aware")
            normalized[name] = value.astimezone(timezone.utc) if value is not None else None
        return normalized