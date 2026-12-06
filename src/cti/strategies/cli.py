"""Replay configurable CTI strategy baselines and evaluate virtual positions."""

import argparse
import json
from datetime import datetime, timezone
from decimal import Decimal
from typing import Sequence

from cti.config import CTIConfig
from cti.evaluation import EvaluationLedger, EvaluationLedgerConfig
from cti.logging import configure_logging
from cti.market_intelligence.source import CoverageWindow, FixtureMarketDataSource
from cti.storage.sqlite import SQLiteRepository
from cti.strategies.baselines import EarlyEntryStrategy, MomentumStrategy, StrategyEngine
from cti.strategies.contracts import EarlyEntryConfig, MomentumConfig


def _parse_aware_datetime(value: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise argparse.ArgumentTypeError("timestamp must be ISO-8601") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise argparse.ArgumentTypeError("timestamp must include a timezone")
    return parsed.astimezone(timezone.utc)


def _parse_cost_scenarios(value: str) -> tuple[int, ...]:
    try:
        return tuple(int(item) for item in value.split(","))
    except ValueError as exc:
        raise argparse.ArgumentTypeError("cost scenarios must be comma-separated basis points") from exc


def main(argv: Sequence[str] | None = None) -> int:
    defaults = CTIConfig.from_env()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixture", required=True, help="Phase 1 JSONL fixture file")
    parser.add_argument("--database", default=str(defaults.database_path))
    parser.add_argument("--source-id", default="fixture")
    parser.add_argument("--coverage-start", required=True, type=_parse_aware_datetime)
    parser.add_argument("--coverage-through", required=True, type=_parse_aware_datetime)
    parser.add_argument("--decision-time", action="append", required=True, type=_parse_aware_datetime)
    parser.add_argument("--min-liquidity-usd", type=Decimal, default=Decimal("10000"))
    parser.add_argument("--max-feature-age-seconds", type=int, default=30)
    parser.add_argument("--early-max-token-age-seconds", type=int, default=600)
    parser.add_argument("--early-trade-window-seconds", type=int, default=60)
    parser.add_argument("--early-min-trades", type=int, default=5)
    parser.add_argument("--early-min-buy-share", type=Decimal, default=Decimal("0.60"))
    parser.add_argument("--momentum-lookback-seconds", type=int, default=300)
    parser.add_argument("--momentum-min-return-pct", type=Decimal, default=Decimal("5"))
    parser.add_argument("--momentum-min-trades", type=int, default=10)
    parser.add_argument("--virtual-notional-usd", type=Decimal, default=Decimal("100"))
    parser.add_argument("--stop-loss-pct", type=Decimal, default=Decimal("8"))
    parser.add_argument("--max-hold-seconds", type=int, default=600)
    parser.add_argument("--cooldown-seconds", type=int, default=60)
    parser.add_argument("--round-trip-cost-bps", type=_parse_cost_scenarios, default=(0, 200, 500))
    args = parser.parse_args(argv)

    if any(decision > args.coverage_through for decision in args.decision_time):
        parser.error("every decision time must be at or before --coverage-through")

    configure_logging(defaults.log_level)
    repository = SQLiteRepository(args.database, defaults.stale_after_seconds)
    coverage = CoverageWindow(
        source_id=args.source_id,
        available_from=args.coverage_start,
        complete_through=args.coverage_through,
    )
    source = FixtureMarketDataSource(args.fixture, repository, [coverage])
    dataset = source.load(args.coverage_through)
    engine = StrategyEngine(
        early_entry=EarlyEntryStrategy(EarlyEntryConfig(
            max_feature_age_seconds=args.max_feature_age_seconds,
            min_liquidity_usd=args.min_liquidity_usd,
            max_token_age_seconds=args.early_max_token_age_seconds,
            trade_window_seconds=args.early_trade_window_seconds,
            min_trades=args.early_min_trades,
            min_buy_share=args.early_min_buy_share,
        )),
        momentum=MomentumStrategy(MomentumConfig(
            max_feature_age_seconds=args.max_feature_age_seconds,
            min_liquidity_usd=args.min_liquidity_usd,
            lookback_seconds=args.momentum_lookback_seconds,
            min_return_pct=args.momentum_min_return_pct,
            min_trades=args.momentum_min_trades,
        )),
    )
    signals = [
        signal
        for decision in args.decision_time
        for signal in engine.evaluate(dataset, decision)
    ]
    ledger = EvaluationLedger(EvaluationLedgerConfig(
        virtual_notional_usd=args.virtual_notional_usd,
        stop_loss_pct=args.stop_loss_pct,
        max_hold_seconds=args.max_hold_seconds,
        max_snapshot_gap_seconds=args.max_feature_age_seconds,
        cooldown_seconds=args.cooldown_seconds,
        round_trip_cost_bps=args.round_trip_cost_bps,
    ))
    report = ledger.evaluate(signals, dataset.events)
    print(json.dumps({
        "signals": [signal.model_dump(mode="json") for signal in signals],
        "evaluation": report.model_dump(mode="json"),
    }, sort_keys=True))
    return 0