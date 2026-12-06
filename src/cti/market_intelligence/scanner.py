"""Transparent, descriptive token activity scanner with point-in-time inputs."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from cti.schemas import DataQualityCode, MarketSnapshot, TokenIdentity, TokenMetadataObservation, TradeEvent
from cti.market_intelligence.source import CoverageWindow, ScanDataset


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("as_of must be timezone-aware")
    return value.astimezone(timezone.utc)


class ScannerConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    trade_window_seconds: int = Field(default=300, gt=0)
    stale_after_seconds: int = Field(default=300, gt=0)


class ScannerCandidate(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    source_id: str
    chain_id: str
    token_address: str
    metadata_source_event_id: str | None = None
    name: str | None = None
    symbol: str | None = None
    metadata_observed_at: datetime | None = None
    as_of: datetime
    latest_snapshot_event_time: datetime | None = None
    latest_snapshot_observed_at: datetime | None = None
    latest_trade_event_time: datetime | None = None
    latest_trade_observed_at: datetime | None = None
    snapshot_age_seconds: float | None = None
    price_usd: Decimal | None = None
    market_cap_usd: Decimal | None = None
    liquidity_usd: Decimal | None = None
    volume_24h_usd: Decimal | None = None
    trade_count: int | None = None
    buy_count: int | None = None
    sell_count: int | None = None
    activity_score: int | None = None
    coverage_complete: bool
    missing_fields: list[str] = Field(default_factory=list)
    quality_warnings: list[str] = Field(default_factory=list)
    score_explanation: str

    @field_validator(
        "as_of",
        "metadata_observed_at",
        "latest_snapshot_event_time",
        "latest_snapshot_observed_at",
        "latest_trade_event_time",
        "latest_trade_observed_at",
    )
    @classmethod
    def normalize_timestamps(cls, value: datetime | None) -> datetime | None:
        return _utc(value) if value is not None else None


class MarketScanner:
    """Rank descriptive market activity; output is not a strategy signal."""

    def __init__(self, config: ScannerConfig | None = None):
        self.config = config or ScannerConfig()

    def scan(self, dataset: ScanDataset, as_of: datetime) -> list[ScannerCandidate]:
        cutoff = _utc(as_of)
        window_start = cutoff - timedelta(seconds=self.config.trade_window_seconds)
        coverage_by_source = {item.source_id: item for item in dataset.coverage_windows}
        metadata_by_token: dict[tuple[str, str, str], list[TokenMetadataObservation]] = {}
        for observation in dataset.token_metadata:
            if observation.observed_at <= cutoff:
                key = (observation.source_id, observation.chain_id, observation.token_address)
                metadata_by_token.setdefault(key, []).append(observation)
        visible_tokens = [
            token for token in dataset.tokens
            if token.first_seen_at <= cutoff
            and (token.source_id, token.chain_id, token.address) in metadata_by_token
        ]
        visible_events = [
            event for event in dataset.events
            if event.event_time <= cutoff and event.observed_at <= cutoff
        ]
        candidates = [
            self._candidate(
                token,
                visible_events,
                metadata_by_token[(token.source_id, token.chain_id, token.address)],
                coverage_by_source.get(token.source_id),
                cutoff,
                window_start,
            )
            for token in visible_tokens
        ]
        return sorted(
            candidates,
            key=lambda item: (
                item.activity_score is None,
                -(item.activity_score or 0),
                item.liquidity_usd is None,
                -(item.liquidity_usd or Decimal(0)),
                item.source_id,
                item.chain_id,
                item.token_address,
            ),
        )

    def _candidate(
        self,
        token: TokenIdentity,
        events: list[MarketSnapshot | TradeEvent],
        metadata_observations: list[TokenMetadataObservation],
        coverage: CoverageWindow | None,
        cutoff: datetime,
        window_start: datetime,
    ) -> ScannerCandidate:
        latest_metadata = max(
            metadata_observations,
            key=lambda item: (item.observed_at, item.source_event_id),
            default=None,
        )
        token_events = [
            event for event in events
            if event.source_id == token.source_id
            and event.chain_id == token.chain_id
            and event.token_address == token.address
        ]
        snapshots = [event for event in token_events if isinstance(event, MarketSnapshot)]
        trades = [
            event for event in token_events
            if isinstance(event, TradeEvent) and window_start <= event.event_time <= cutoff
        ]
        latest_snapshot = max(snapshots, key=lambda event: (event.event_time, event.source_event_id), default=None)
        latest_trade = max(trades, key=lambda event: (event.event_time, event.source_event_id), default=None)

        coverage_complete = bool(
            coverage
            and coverage.available_from <= window_start
            and coverage.complete_through >= cutoff
        )
        warnings: set[str] = set()
        missing_fields: set[str] = set()
        if latest_metadata is None:
            missing_fields.update(("name", "symbol"))
            warnings.add("no_token_metadata_observation_as_of_decision_time")
        else:
            if latest_metadata.name is None:
                missing_fields.add("name")
            if latest_metadata.symbol is None:
                missing_fields.add("symbol")
            missing_fields.update(latest_metadata.data_quality.missing_fields)
            if (cutoff - latest_metadata.observed_at).total_seconds() > self.config.stale_after_seconds:
                warnings.add("token_metadata_is_stale_at_decision_time")
            warnings.update(
                f"token_metadata:{issue.code.value}:{issue.message}"
                for issue in latest_metadata.data_quality.issues
            )
        snapshot_age = None
        snapshot_marked_stale = False
        if latest_snapshot is None:
            missing_fields.update(("price_usd", "market_cap_usd", "liquidity_usd", "volume_24h_usd"))
            warnings.add("no_snapshot_available_as_of_decision_time")
        else:
            snapshot_age = max(0.0, (cutoff - latest_snapshot.event_time).total_seconds())
            snapshot_marked_stale = any(
                issue.code is DataQualityCode.STALE
                for issue in latest_snapshot.data_quality.issues
            )
            for field in ("price_usd", "market_cap_usd", "liquidity_usd", "volume_24h_usd"):
                if getattr(latest_snapshot, field) is None:
                    missing_fields.add(field)
            for field in latest_snapshot.data_quality.missing_fields:
                missing_fields.add(field)
            if snapshot_age > self.config.stale_after_seconds:
                warnings.add("latest_snapshot_is_stale_at_decision_time")
        for event in token_events:
            warnings.update(self._quality_warnings(event))

        if coverage_complete:
            trade_count = len(trades)
            buy_count = sum(event.side == "buy" for event in trades)
            sell_count = sum(event.side == "sell" for event in trades)
        else:
            trade_count = buy_count = sell_count = None
            missing_fields.add("trade_activity_coverage")
            warnings.add("trade_activity_coverage_does_not_cover_full_window")

        snapshot_is_fresh = bool(
            latest_snapshot and snapshot_age is not None
            and snapshot_age <= self.config.stale_after_seconds
            and not snapshot_marked_stale
        )
        if coverage_complete and snapshot_is_fresh:
            activity_score = trade_count
            explanation = f"activity score = {trade_count} observed trades in the preceding {self.config.trade_window_seconds}s"
        else:
            activity_score = None
            explanation = "unranked: complete trade coverage and a fresh snapshot are required"

        return ScannerCandidate(
            source_id=token.source_id,
            chain_id=token.chain_id,
            token_address=token.address,
            metadata_source_event_id=latest_metadata.source_event_id if latest_metadata else None,
            name=latest_metadata.name if latest_metadata else None,
            symbol=latest_metadata.symbol if latest_metadata else None,
            metadata_observed_at=latest_metadata.observed_at if latest_metadata else None,
            as_of=cutoff,
            latest_snapshot_event_time=latest_snapshot.event_time if latest_snapshot else None,
            latest_snapshot_observed_at=latest_snapshot.observed_at if latest_snapshot else None,
            latest_trade_event_time=latest_trade.event_time if latest_trade else None,
            latest_trade_observed_at=latest_trade.observed_at if latest_trade else None,
            snapshot_age_seconds=snapshot_age,
            price_usd=latest_snapshot.price_usd if latest_snapshot else None,
            market_cap_usd=latest_snapshot.market_cap_usd if latest_snapshot else None,
            liquidity_usd=latest_snapshot.liquidity_usd if latest_snapshot else None,
            volume_24h_usd=latest_snapshot.volume_24h_usd if latest_snapshot else None,
            trade_count=trade_count,
            buy_count=buy_count,
            sell_count=sell_count,
            activity_score=activity_score,
            coverage_complete=coverage_complete,
            missing_fields=sorted(missing_fields),
            quality_warnings=sorted(warnings),
            score_explanation=explanation,
        )

    @staticmethod
    def _quality_warnings(event: MarketSnapshot | TradeEvent) -> set[str]:
        return {
            f"{issue.code.value}:{issue.message}"
            for issue in event.data_quality.issues
            if issue.code in {DataQualityCode.STALE, DataQualityCode.OUT_OF_ORDER}
        }