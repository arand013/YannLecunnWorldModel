"""Input contracts and offline implementations for scanner data sources."""

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Protocol

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from cti.replay import ingest_fixture
from cti.schemas import MarketSnapshot, TokenIdentity, TokenMetadataObservation, TradeEvent
from cti.storage.sqlite import SQLiteRepository


def _normalize_utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("coverage timestamps must be timezone-aware")
    return value.astimezone(timezone.utc)


class CoverageWindow(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    source_id: str = Field(min_length=1)
    available_from: datetime
    complete_through: datetime

    @field_validator("available_from", "complete_through")
    @classmethod
    def normalize_timestamps(cls, value: datetime) -> datetime:
        return _normalize_utc(value)

    @model_validator(mode="after")
    def validate_order(self):
        if self.complete_through < self.available_from:
            raise ValueError("complete_through must be on or after available_from")
        return self


@dataclass(frozen=True)
class ScanDataset:
    tokens: tuple[TokenIdentity, ...]
    events: tuple[MarketSnapshot | TradeEvent, ...]
    coverage_windows: tuple[CoverageWindow, ...]
    token_metadata: tuple[TokenMetadataObservation, ...] = ()


class MarketDataSource(Protocol):
    """Load point-in-time market records and explicit source coverage."""

    def load(self, as_of: datetime) -> ScanDataset:
        """Return records available by as_of and their declared coverage."""


class SQLiteMarketDataSource:
    """Read scanner inputs from Phase 1 SQLite storage."""

    def __init__(
        self,
        repository: SQLiteRepository,
        coverage_windows: tuple[CoverageWindow, ...] | list[CoverageWindow],
    ):
        self.repository = repository
        self.coverage_windows = tuple(coverage_windows)
        source_ids = [window.source_id for window in self.coverage_windows]
        if len(source_ids) != len(set(source_ids)):
            raise ValueError("only one coverage window is allowed per source")

    def load(self, as_of: datetime) -> ScanDataset:
        cutoff = _normalize_utc(as_of)
        tokens = tuple(self.repository.list_tokens(as_of=cutoff))
        events = tuple(self.repository.list_events(as_of=cutoff))
        metadata = tuple(self.repository.list_token_metadata(as_of=cutoff))
        return ScanDataset(tokens, events, self.coverage_windows, metadata)


class FixtureMarketDataSource(SQLiteMarketDataSource):
    """Ingest a JSONL fixture idempotently, then read it through SQLite."""

    def __init__(
        self,
        fixture_path: str | Path,
        repository: SQLiteRepository,
        coverage_windows: tuple[CoverageWindow, ...] | list[CoverageWindow],
    ):
        super().__init__(repository, coverage_windows)
        self.fixture_path = Path(fixture_path)

    def load(self, as_of: datetime) -> ScanDataset:
        cutoff = _normalize_utc(as_of)
        ingest_fixture(self.fixture_path, self.repository, rejected_at=cutoff)
        return super().load(cutoff)