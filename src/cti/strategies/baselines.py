"""Deterministic early-entry and momentum signal baselines."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal

from cti.market_intelligence.scanner import MarketScanner, ScannerCandidate
from cti.market_intelligence.source import CoverageWindow, ScanDataset
from cti.schemas import DataQualityCode, MarketSnapshot, TokenIdentity, TradeEvent
from cti.strategies.contracts import (
    EarlyEntryConfig,
    MomentumConfig,
    SignalState,
    StrategySignal,
)


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("decision time must be timezone-aware")
    return value.astimezone(timezone.utc)


def _visible_events(dataset: ScanDataset, token: TokenIdentity, cutoff: datetime):
    return [
        event for event in dataset.events
        if event.source_id == token.source_id
        and event.chain_id == token.chain_id
        and event.token_address == token.address
        and event.event_time <= cutoff
        and event.observed_at <= cutoff
    ]


def _signal(
    *, strategy_name: str, strategy_version: str, config_version: str,
    token: TokenIdentity, decision_time: datetime, state: SignalState,
    reason_codes: list[str], reasons: list[str],
    feature_values: dict[str, Decimal | int | float | str | bool | None],
    feature_timestamps: dict[str, datetime | None],
) -> StrategySignal:
    return StrategySignal(
        strategy_name=strategy_name,
        strategy_version=strategy_version,
        config_version=config_version,
        source_id=token.source_id,
        chain_id=token.chain_id,
        token_address=token.address,
        decision_time=decision_time,
        state=state,
        reason_codes=reason_codes,
        reasons=reasons,
        feature_values=feature_values,
        feature_timestamps=feature_timestamps,
    )


class EarlyEntryStrategy:
    def __init__(self, config: EarlyEntryConfig | None = None):
        self.config = config or EarlyEntryConfig()

    def evaluate(
        self,
        dataset: ScanDataset,
        token: TokenIdentity,
        candidate: ScannerCandidate,
        decision_time: datetime,
    ) -> StrategySignal:
        cutoff = _utc(decision_time)
        window_start = cutoff - timedelta(seconds=self.config.trade_window_seconds)
        age_seconds = (cutoff - token.first_seen_at).total_seconds()
        coverage = next(
            (item for item in dataset.coverage_windows if item.source_id == token.source_id),
            None,
        )
        coverage_complete = bool(
            coverage
            and coverage.available_from <= window_start
            and coverage.complete_through >= cutoff
        )
        window_trades = [
            event for event in _visible_events(dataset, token, cutoff)
            if isinstance(event, TradeEvent) and window_start <= event.event_time <= cutoff
        ]
        latest_snapshot = max(
            (
                event for event in _visible_events(dataset, token, cutoff)
                if isinstance(event, MarketSnapshot)
            ),
            key=lambda event: (event.event_time, event.source_event_id),
            default=None,
        )
        trade_count = len(window_trades) if coverage_complete else None
        buy_count = sum(event.side == "buy" for event in window_trades) if coverage_complete else None
        features: dict[str, Decimal | int | float | str | bool | None] = {
            "token_age_seconds": age_seconds,
            "liquidity_usd": candidate.liquidity_usd,
            "trade_window_seconds": self.config.trade_window_seconds,
            "trade_count": trade_count,
            "buy_count": buy_count,
            "buy_share": None,
            "snapshot_age_seconds": candidate.snapshot_age_seconds,
        }
        timestamps = {
            "token_first_seen": token.first_seen_at,
            "snapshot_event_time": candidate.latest_snapshot_event_time,
            "snapshot_observed_at": candidate.latest_snapshot_observed_at,
            "latest_trade_event_time": max((event.event_time for event in window_trades), default=None),
            "latest_trade_observed_at": max((event.observed_at for event in window_trades), default=None),
        }

        if trade_count is not None and buy_count is not None:
            features["buy_share"] = (
                Decimal(buy_count) / Decimal(trade_count)
                if trade_count
                else Decimal(0)
            )

        missing = candidate.liquidity_usd is None or trade_count is None or buy_count is None
        stale = (
            candidate.snapshot_age_seconds is None
            or candidate.snapshot_age_seconds > self.config.max_feature_age_seconds
            or bool(latest_snapshot and any(
                issue.code is DataQualityCode.STALE for issue in latest_snapshot.data_quality.issues
            ))
        )
        if age_seconds < 0 or missing or stale or not coverage_complete:
            codes = []
            if age_seconds < 0:
                codes.append("token_not_yet_observed")
            if missing or not candidate.coverage_complete:
                codes.append("required_feature_unavailable")
            if stale:
                codes.append("required_feature_stale")
            return _signal(
                strategy_name="early_entry",
                strategy_version=self.config.strategy_version,
                config_version=self.config.config_version,
                token=token,
                decision_time=cutoff,
                state=SignalState.ABSTAIN,
                reason_codes=codes,
                reasons=["Required point-in-time features are missing, stale, or incomplete."],
                feature_values=features,
                feature_timestamps=timestamps,
            )

        buy_share = features["buy_share"]
        assert isinstance(buy_share, Decimal)
        checks = [
            (age_seconds <= self.config.max_token_age_seconds, "token_age_within_limit", "Token is within the configured early-entry age limit."),
            (candidate.liquidity_usd >= self.config.min_liquidity_usd, "liquidity_meets_minimum", "Liquidity meets the configured minimum."),
            (trade_count >= self.config.min_trades, "trade_activity_meets_minimum", "Recent trade count meets the configured minimum."),
            (buy_share >= self.config.min_buy_share, "buy_share_meets_minimum", "Buy-side trade-count share meets the configured minimum."),
        ]
        passed = [item for item in checks if item[0]]
        failed = [item for item in checks if not item[0]]
        state = SignalState.ENTER if not failed else SignalState.REJECT
        selected = passed if not failed else failed
        return _signal(
            strategy_name="early_entry",
            strategy_version=self.config.strategy_version,
            config_version=self.config.config_version,
            token=token,
            decision_time=cutoff,
            state=state,
            reason_codes=[item[1] for item in selected],
            reasons=[item[2] for item in selected],
            feature_values=features,
            feature_timestamps=timestamps,
        )


class MomentumStrategy:
    def __init__(self, config: MomentumConfig | None = None):
        self.config = config or MomentumConfig()

    def evaluate(
        self,
        dataset: ScanDataset,
        token: TokenIdentity,
        candidate: ScannerCandidate,
        decision_time: datetime,
    ) -> StrategySignal:
        cutoff = _utc(decision_time)
        window_start = cutoff - timedelta(seconds=self.config.lookback_seconds)
        coverage = next(
            (item for item in dataset.coverage_windows if item.source_id == token.source_id),
            None,
        )
        complete = bool(
            coverage
            and coverage.available_from <= window_start
            and coverage.complete_through >= cutoff
        )
        events = _visible_events(dataset, token, cutoff)
        snapshots = sorted(
            (event for event in events if isinstance(event, MarketSnapshot)),
            key=lambda event: (event.event_time, event.source_event_id),
        )
        trades = [
            event for event in events
            if isinstance(event, TradeEvent) and window_start <= event.event_time <= cutoff
        ]
        base_snapshot = max(
            (event for event in snapshots if event.event_time <= window_start),
            key=lambda event: (event.event_time, event.source_event_id),
            default=None,
        )
        latest_snapshot = max(
            snapshots,
            key=lambda event: (event.event_time, event.source_event_id),
            default=None,
        )
        latest_trade = max(
            trades,
            key=lambda event: (event.event_time, event.source_event_id),
            default=None,
        )
        return_pct = None
        if (
            base_snapshot and latest_snapshot
            and base_snapshot.price_usd is not None
            and latest_snapshot.price_usd is not None
        ):
            return_pct = (
                (latest_snapshot.price_usd - base_snapshot.price_usd)
                / base_snapshot.price_usd
                * Decimal(100)
            )

        features: dict[str, Decimal | int | float | str | bool | None] = {
            "return_pct": return_pct,
            "trade_count": len(trades) if complete else None,
            "liquidity_usd": candidate.liquidity_usd,
            "coverage_complete": complete,
            "snapshot_age_seconds": candidate.snapshot_age_seconds,
        }
        timestamps = {
            "window_start": window_start,
            "base_snapshot_event_time": base_snapshot.event_time if base_snapshot else None,
            "base_snapshot_observed_at": base_snapshot.observed_at if base_snapshot else None,
            "latest_snapshot_event_time": latest_snapshot.event_time if latest_snapshot else None,
            "latest_snapshot_observed_at": latest_snapshot.observed_at if latest_snapshot else None,
            "latest_trade_event_time": latest_trade.event_time if latest_trade else None,
            "latest_trade_observed_at": latest_trade.observed_at if latest_trade else None,
        }

        stale = (
            candidate.snapshot_age_seconds is None
            or candidate.snapshot_age_seconds > self.config.max_feature_age_seconds
            or bool(latest_snapshot and any(
                issue.code is DataQualityCode.STALE for issue in latest_snapshot.data_quality.issues
            ))
        )
        missing = (
            not complete or return_pct is None or candidate.liquidity_usd is None
        )
        if stale or missing:
            codes = []
            if stale:
                codes.append("required_feature_stale")
            if missing:
                codes.append("required_feature_unavailable")
            return _signal(
                strategy_name="momentum",
                strategy_version=self.config.strategy_version,
                config_version=self.config.config_version,
                token=token,
                decision_time=cutoff,
                state=SignalState.ABSTAIN,
                reason_codes=codes,
                reasons=["Required point-in-time features are missing, stale, or incomplete."],
                feature_values=features,
                feature_timestamps=timestamps,
            )

        checks = [
            (return_pct >= self.config.min_return_pct, "return_meets_minimum", "Lookback return meets the configured minimum."),
            (len(trades) >= self.config.min_trades, "trade_activity_meets_minimum", "Lookback trade count meets the configured minimum."),
            (candidate.liquidity_usd >= self.config.min_liquidity_usd, "liquidity_meets_minimum", "Liquidity meets the configured minimum."),
        ]
        passed = [item for item in checks if item[0]]
        failed = [item for item in checks if not item[0]]
        state = SignalState.ENTER if not failed else SignalState.REJECT
        selected = passed if not failed else failed
        return _signal(
            strategy_name="momentum",
            strategy_version=self.config.strategy_version,
            config_version=self.config.config_version,
            token=token,
            decision_time=cutoff,
            state=state,
            reason_codes=[item[1] for item in selected],
            reasons=[item[2] for item in selected],
            feature_values=features,
            feature_timestamps=timestamps,
        )


class StrategyEngine:
    def __init__(
        self,
        early_entry: EarlyEntryStrategy | None = None,
        momentum: MomentumStrategy | None = None,
        scanner: MarketScanner | None = None,
    ):
        self.early_entry = early_entry or EarlyEntryStrategy()
        self.momentum = momentum or MomentumStrategy()
        self.scanner = scanner or MarketScanner()

    def evaluate(self, dataset: ScanDataset, decision_time: datetime) -> list[StrategySignal]:
        cutoff = _utc(decision_time)
        candidates = self.scanner.scan(dataset, cutoff)
        metadata_available = {
            (item.source_id, item.chain_id, item.token_address)
            for item in dataset.token_metadata
            if item.observed_at <= cutoff
        }
        tokens = {
            (token.source_id, token.chain_id, token.address): token
            for token in dataset.tokens
            if token.first_seen_at <= cutoff
            and (token.source_id, token.chain_id, token.address) in metadata_available
        }
        signals = []
        for candidate in candidates:
            token = tokens[(candidate.source_id, candidate.chain_id, candidate.token_address)]
            signals.append(self.early_entry.evaluate(dataset, token, candidate, cutoff))
            signals.append(self.momentum.evaluate(dataset, token, candidate, cutoff))
        return sorted(
            signals,
            key=lambda signal: (
                signal.decision_time,
                signal.source_id,
                signal.chain_id,
                signal.token_address,
                signal.strategy_name,
            ),
        )