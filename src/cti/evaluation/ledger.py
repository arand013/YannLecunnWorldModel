"""Minimal virtual-position ledger for deterministic strategy evaluation."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from cti.schemas import MarketSnapshot, TradeEvent
from cti.strategies.contracts import SignalState, StrategySignal


class EvaluationLedgerConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    config_version: str = "1.0"
    virtual_notional_usd: Decimal = Field(default=Decimal("100"), gt=0)
    stop_loss_pct: Decimal = Field(default=Decimal("8"), gt=0, lt=100)
    max_hold_seconds: int = Field(default=600, gt=0)
    max_snapshot_gap_seconds: int = Field(default=30, gt=0)
    cooldown_seconds: int = Field(default=60, ge=0)
    round_trip_cost_bps: tuple[int, ...] = (0, 200, 500)

    @model_validator(mode="after")
    def validate_cost_scenarios(self):
        if not self.round_trip_cost_bps:
            raise ValueError("at least one round-trip cost scenario is required")
        if any(value < 0 for value in self.round_trip_cost_bps):
            raise ValueError("round-trip costs cannot be negative")
        if len(set(self.round_trip_cost_bps)) != len(self.round_trip_cost_bps):
            raise ValueError("round-trip cost scenarios must be unique")
        return self


class EvaluatedPosition(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    strategy_name: Literal["early_entry", "momentum"]
    source_id: str
    chain_id: str
    token_address: str
    signal_time: datetime
    status: Literal[
        "closed",
        "no_entry_snapshot",
        "open_no_exit_snapshot",
        "suppressed_open_position",
        "suppressed_cooldown",
    ]
    entry_event_id: str | None = None
    entry_event_time: datetime | None = None
    entry_observed_at: datetime | None = None
    entry_price_usd: Decimal | None = None
    exit_event_id: str | None = None
    exit_event_time: datetime | None = None
    exit_observed_at: datetime | None = None
    exit_price_usd: Decimal | None = None
    exit_reason: str | None = None
    gross_return_pct: Decimal | None = None
    gross_pnl_usd: Decimal | None = None
    net_pnl_usd_by_cost_bps: dict[str, Decimal] = Field(default_factory=dict)
    exposure_seconds: float = 0


class CostScenarioSummary(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    round_trip_cost_bps: int
    closed_positions: int
    wins: int
    losses: int
    breakevens: int
    average_win_usd: Decimal | None
    average_loss_usd: Decimal | None
    net_pnl_usd: Decimal
    max_per_position_drawdown_pct: Decimal


class StrategyEvaluationSummary(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    strategy_name: Literal["early_entry", "momentum"]
    signal_count: int
    entry_signal_count: int
    completed_position_count: int
    no_entry_snapshot_count: int
    open_position_count: int
    suppressed_signal_count: int
    total_exposure_seconds: float
    cost_scenarios: list[CostScenarioSummary]


class EvaluationReport(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    config_version: str
    signal_count: int
    entry_signal_count: int
    completed_position_count: int
    no_entry_snapshot_count: int
    open_position_count: int
    suppressed_signal_count: int
    total_exposure_seconds: float
    positions: list[EvaluatedPosition]
    cost_scenarios: list[CostScenarioSummary]
    strategy_summaries: list[StrategyEvaluationSummary]


class EvaluationLedger:
    """Evaluate long-only virtual positions; never submits or simulates orders."""

    def __init__(self, config: EvaluationLedgerConfig | None = None):
        self.config = config or EvaluationLedgerConfig()

    def evaluate(
        self,
        signals: list[StrategySignal],
        events: tuple[MarketSnapshot | TradeEvent, ...] | list[MarketSnapshot | TradeEvent],
    ) -> EvaluationReport:
        snapshots = sorted(
            (event for event in events if isinstance(event, MarketSnapshot)),
            key=lambda item: (item.event_time, item.source_id, item.source_event_id),
        )
        positions: list[EvaluatedPosition] = []
        closed_at: dict[tuple[str, str, str, str], datetime] = {}
        open_until: dict[tuple[str, str, str, str], datetime | None] = {}
        ordered_signals = sorted(
            signals,
            key=lambda signal: (
                signal.decision_time,
                signal.source_id,
                signal.chain_id,
                signal.token_address,
                signal.strategy_name,
            ),
        )

        for signal in ordered_signals:
            if signal.state is not SignalState.ENTER:
                continue
            key = (signal.strategy_name, signal.source_id, signal.chain_id, signal.token_address)
            if key in open_until and (open_until[key] is None or signal.decision_time < open_until[key]):
                positions.append(self._suppressed(signal, "suppressed_open_position"))
                continue
            last_close = closed_at.get(key)
            if last_close and signal.decision_time < last_close + timedelta(seconds=self.config.cooldown_seconds):
                positions.append(self._suppressed(signal, "suppressed_cooldown"))
                continue

            eligible = [
                snapshot for snapshot in snapshots
                if snapshot.source_id == signal.source_id
                and snapshot.chain_id == signal.chain_id
                and snapshot.token_address == signal.token_address
                and snapshot.event_time > signal.decision_time
                and snapshot.observed_at >= signal.decision_time
                and snapshot.observed_at >= snapshot.event_time
                and snapshot.price_usd is not None
                and (snapshot.observed_at - snapshot.event_time).total_seconds()
                    <= self.config.max_snapshot_gap_seconds
            ]
            if not eligible:
                positions.append(EvaluatedPosition(
                    strategy_name=signal.strategy_name,
                    source_id=signal.source_id,
                    chain_id=signal.chain_id,
                    token_address=signal.token_address,
                    signal_time=signal.decision_time,
                    status="no_entry_snapshot",
                ))
                continue

            entry = eligible[0]
            exit_snapshot, exit_reason = self._find_exit(entry, eligible[1:])
            if exit_snapshot is None:
                position = EvaluatedPosition(
                    strategy_name=signal.strategy_name,
                    source_id=signal.source_id,
                    chain_id=signal.chain_id,
                    token_address=signal.token_address,
                    signal_time=signal.decision_time,
                    status="open_no_exit_snapshot",
                    entry_event_id=entry.source_event_id,
                    entry_event_time=entry.event_time,
                    entry_observed_at=entry.observed_at,
                    entry_price_usd=entry.price_usd,
                    exposure_seconds=max(0.0, (eligible[-1].event_time - entry.event_time).total_seconds()),
                )
                positions.append(position)
                open_until[key] = None
                continue

            gross_return_pct = (
                (exit_snapshot.price_usd - entry.price_usd) / entry.price_usd * Decimal(100)
            )
            gross_pnl_usd = self.config.virtual_notional_usd * gross_return_pct / Decimal(100)
            net_pnl_by_cost = {
                str(cost_bps): gross_pnl_usd
                - self.config.virtual_notional_usd * Decimal(cost_bps) / Decimal(10_000)
                for cost_bps in self.config.round_trip_cost_bps
            }
            position = EvaluatedPosition(
                strategy_name=signal.strategy_name,
                source_id=signal.source_id,
                chain_id=signal.chain_id,
                token_address=signal.token_address,
                signal_time=signal.decision_time,
                status="closed",
                entry_event_id=entry.source_event_id,
                entry_event_time=entry.event_time,
                entry_observed_at=entry.observed_at,
                entry_price_usd=entry.price_usd,
                exit_event_id=exit_snapshot.source_event_id,
                exit_event_time=exit_snapshot.event_time,
                exit_observed_at=exit_snapshot.observed_at,
                exit_price_usd=exit_snapshot.price_usd,
                exit_reason=exit_reason,
                gross_return_pct=gross_return_pct,
                gross_pnl_usd=gross_pnl_usd,
                net_pnl_usd_by_cost_bps=net_pnl_by_cost,
                exposure_seconds=max(0.0, (exit_snapshot.event_time - entry.event_time).total_seconds()),
            )
            positions.append(position)
            closed_at[key] = exit_snapshot.event_time
            open_until.pop(key, None)

        closed_positions = [position for position in positions if position.status == "closed"]
        cost_summaries = [self._summarize_cost(closed_positions, cost_bps) for cost_bps in self.config.round_trip_cost_bps]
        strategy_summaries = [
            self._summarize_strategy(
                strategy_name,
                [signal for signal in ordered_signals if signal.strategy_name == strategy_name],
                [position for position in positions if position.strategy_name == strategy_name],
            )
            for strategy_name in sorted({signal.strategy_name for signal in ordered_signals})
        ]
        entry_count = sum(signal.state is SignalState.ENTER for signal in ordered_signals)
        return EvaluationReport(
            config_version=self.config.config_version,
            signal_count=len(ordered_signals),
            entry_signal_count=entry_count,
            completed_position_count=len(closed_positions),
            no_entry_snapshot_count=sum(position.status == "no_entry_snapshot" for position in positions),
            open_position_count=sum(position.status == "open_no_exit_snapshot" for position in positions),
            suppressed_signal_count=sum(
                position.status in {"suppressed_cooldown", "suppressed_open_position"}
                for position in positions
            ),
            total_exposure_seconds=sum(position.exposure_seconds for position in positions),
            positions=positions,
            cost_scenarios=cost_summaries,
            strategy_summaries=strategy_summaries,
        )

    def _find_exit(
        self,
        entry: MarketSnapshot,
        later_snapshots: list[MarketSnapshot],
    ) -> tuple[MarketSnapshot | None, str | None]:
        previous_time = entry.event_time
        stop_price = entry.price_usd * (Decimal(1) - self.config.stop_loss_pct / Decimal(100))
        maximum_hold = entry.event_time + timedelta(seconds=self.config.max_hold_seconds)
        for snapshot in later_snapshots:
            if (snapshot.event_time - previous_time).total_seconds() > self.config.max_snapshot_gap_seconds:
                return snapshot, "stale_data_gap"
            if snapshot.price_usd <= stop_price:
                return snapshot, "stop_loss"
            if snapshot.event_time >= maximum_hold:
                return snapshot, "max_hold"
            previous_time = snapshot.event_time
        return None, None

    @staticmethod
    def _suppressed(signal: StrategySignal, status: Literal["suppressed_open_position", "suppressed_cooldown"]):
        return EvaluatedPosition(
            strategy_name=signal.strategy_name,
            source_id=signal.source_id,
            chain_id=signal.chain_id,
            token_address=signal.token_address,
            signal_time=signal.decision_time,
            status=status,
        )

    def _summarize_cost(
        self,
        positions: list[EvaluatedPosition],
        cost_bps: int,
    ) -> CostScenarioSummary:
        net_values = [position.net_pnl_usd_by_cost_bps[str(cost_bps)] for position in positions]
        winning_values = [value for value in net_values if value > 0]
        losing_values = [value for value in net_values if value < 0]
        drawdowns = [
            max(Decimal(0), -net_value / self.config.virtual_notional_usd * Decimal(100))
            for net_value in net_values
        ]
        return CostScenarioSummary(
            round_trip_cost_bps=cost_bps,
            closed_positions=len(positions),
            wins=len(winning_values),
            losses=len(losing_values),
            breakevens=sum(value == 0 for value in net_values),
            average_win_usd=(sum(winning_values, Decimal(0)) / len(winning_values)) if winning_values else None,
            average_loss_usd=(sum(losing_values, Decimal(0)) / len(losing_values)) if losing_values else None,
            net_pnl_usd=sum(net_values, Decimal(0)),
            max_per_position_drawdown_pct=max(drawdowns, default=Decimal(0)),
        )

    def _summarize_strategy(
        self,
        strategy_name: Literal["early_entry", "momentum"],
        signals: list[StrategySignal],
        positions: list[EvaluatedPosition],
    ) -> StrategyEvaluationSummary:
        closed = [position for position in positions if position.status == "closed"]
        return StrategyEvaluationSummary(
            strategy_name=strategy_name,
            signal_count=len(signals),
            entry_signal_count=sum(signal.state is SignalState.ENTER for signal in signals),
            completed_position_count=len(closed),
            no_entry_snapshot_count=sum(position.status == "no_entry_snapshot" for position in positions),
            open_position_count=sum(position.status == "open_no_exit_snapshot" for position in positions),
            suppressed_signal_count=sum(
                position.status in {"suppressed_cooldown", "suppressed_open_position"}
                for position in positions
            ),
            total_exposure_seconds=sum(position.exposure_seconds for position in positions),
            cost_scenarios=[
                self._summarize_cost(closed, cost_bps)
                for cost_bps in self.config.round_trip_cost_bps
            ],
        )