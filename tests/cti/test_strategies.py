import json
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

from cti.market_intelligence import CoverageWindow, FixtureMarketDataSource, MarketScanner, ScannerConfig
from cti.market_intelligence.source import ScanDataset
from cti.schemas import DataQualityCode, DataQualityMetadata, MarketSnapshot, QualityIssue
from cti.storage.sqlite import SQLiteRepository
from cti.strategies.cli import main
from cti.strategies import (
    EarlyEntryConfig,
    EarlyEntryStrategy,
    MomentumConfig,
    MomentumStrategy,
    SignalState,
    StrategyEngine,
)

FIXTURE = Path(__file__).parents[1] / "fixtures" / "cti_strategy_events.jsonl"
DECISION = datetime(2026, 1, 1, 0, 9, 55, tzinfo=timezone.utc)
START = datetime(2026, 1, 1, 0, 0, 0, tzinfo=timezone.utc)
END = datetime(2026, 1, 1, 0, 10, 15, tzinfo=timezone.utc)


def make_source(tmp_path, coverage_start=START, coverage_end=END):
    repository = SQLiteRepository(tmp_path / "cti.sqlite3")
    coverage = CoverageWindow(
        source_id="fixture",
        available_from=coverage_start,
        complete_through=coverage_end,
    )
    return FixtureMarketDataSource(FIXTURE, repository, [coverage])


def test_early_entry_uses_its_own_trade_window_and_emits_auditable_signal(tmp_path):
    dataset = make_source(tmp_path).load(DECISION)
    token = dataset.tokens[0]
    candidate = MarketScanner(ScannerConfig(trade_window_seconds=300)).scan(dataset, DECISION)[0]

    signal = EarlyEntryStrategy().evaluate(dataset, token, candidate, DECISION)

    assert signal.state is SignalState.ENTER
    assert signal.strategy_version == "early-entry-v1"
    assert signal.feature_values["trade_count"] == 5
    assert signal.feature_values["buy_count"] == 3
    assert signal.feature_values["buy_share"] == Decimal("0.6")
    assert signal.feature_timestamps["snapshot_event_time"] == datetime(2026, 1, 1, 0, 9, 50, tzinfo=timezone.utc)
    assert all(value is None or value <= DECISION for value in signal.feature_timestamps.values())


def test_early_entry_adjustable_boundaries_reject_without_abstaining(tmp_path):
    dataset = make_source(tmp_path).load(DECISION)
    token = dataset.tokens[0]
    candidate = MarketScanner().scan(dataset, DECISION)[0]

    too_little_liquidity = EarlyEntryStrategy(EarlyEntryConfig(min_liquidity_usd=Decimal("20001")))
    too_few_trades = EarlyEntryStrategy(EarlyEntryConfig(min_trades=6))
    too_low_buy_share = EarlyEntryStrategy(EarlyEntryConfig(min_buy_share=Decimal("0.61")))

    assert too_little_liquidity.evaluate(dataset, token, candidate, DECISION).state is SignalState.REJECT
    assert too_few_trades.evaluate(dataset, token, candidate, DECISION).state is SignalState.REJECT
    assert too_low_buy_share.evaluate(dataset, token, candidate, DECISION).state is SignalState.REJECT


def test_early_entry_accepts_exact_configured_threshold_boundaries(tmp_path):
    dataset = make_source(tmp_path).load(DECISION)
    token = dataset.tokens[0]
    candidate = MarketScanner().scan(dataset, DECISION)[0]
    exact_thresholds = EarlyEntryStrategy(EarlyEntryConfig(
        max_token_age_seconds=595,
        min_liquidity_usd=Decimal("20000"),
        min_trades=5,
        min_buy_share=Decimal("0.60"),
    ))

    assert exact_thresholds.evaluate(dataset, token, candidate, DECISION).state is SignalState.ENTER
    just_too_young = EarlyEntryStrategy(EarlyEntryConfig(max_token_age_seconds=594))
    assert just_too_young.evaluate(dataset, token, candidate, DECISION).state is SignalState.REJECT


def test_early_entry_abstains_when_its_own_window_is_not_covered(tmp_path):
    window_start = DECISION - timedelta(seconds=60)
    dataset = make_source(tmp_path, coverage_start=window_start + timedelta(seconds=1)).load(DECISION)
    token = dataset.tokens[0]
    candidate = MarketScanner().scan(dataset, DECISION)[0]

    signal = EarlyEntryStrategy().evaluate(dataset, token, candidate, DECISION)

    assert signal.state is SignalState.ABSTAIN
    assert "required_feature_unavailable" in signal.reason_codes


def test_momentum_uses_only_visible_prices_and_adjustable_return_boundary(tmp_path):
    dataset = make_source(tmp_path).load(DECISION)
    token = dataset.tokens[0]
    candidate = MarketScanner(ScannerConfig(trade_window_seconds=300)).scan(dataset, DECISION)[0]

    signal = MomentumStrategy().evaluate(dataset, token, candidate, DECISION)
    above_boundary = MomentumStrategy(MomentumConfig(min_return_pct=Decimal("6.01")))
    rejected = above_boundary.evaluate(dataset, token, candidate, DECISION)

    assert signal.state is SignalState.ENTER
    assert signal.feature_values["return_pct"] == Decimal("6.00")
    assert signal.feature_values["trade_count"] == 13
    assert signal.feature_timestamps["latest_snapshot_event_time"] == datetime(2026, 1, 1, 0, 9, 50, tzinfo=timezone.utc)
    assert signal.feature_timestamps["latest_trade_observed_at"] == datetime(2026, 1, 1, 0, 9, 40, tzinfo=timezone.utc)
    assert rejected.state is SignalState.REJECT

    exact_thresholds = MomentumStrategy(MomentumConfig(
        min_liquidity_usd=Decimal("20000"),
        min_return_pct=Decimal("6.00"),
        min_trades=13,
    ))
    assert exact_thresholds.evaluate(dataset, token, candidate, DECISION).state is SignalState.ENTER
    too_many_required_trades = MomentumStrategy(MomentumConfig(min_trades=14))
    assert too_many_required_trades.evaluate(dataset, token, candidate, DECISION).state is SignalState.REJECT


def test_momentum_abstains_without_full_price_lookback_coverage(tmp_path):
    window_start = DECISION - timedelta(seconds=300)
    dataset = make_source(tmp_path, coverage_start=window_start + timedelta(seconds=1)).load(DECISION)
    token = dataset.tokens[0]
    candidate = MarketScanner().scan(dataset, DECISION)[0]

    signal = MomentumStrategy().evaluate(dataset, token, candidate, DECISION)

    assert signal.state is SignalState.ABSTAIN
    assert "required_feature_unavailable" in signal.reason_codes


def test_stale_historical_snapshot_does_not_poison_fresh_latest_snapshot(tmp_path):
    dataset = make_source(tmp_path).load(DECISION)
    token = dataset.tokens[0]
    stale_historical = MarketSnapshot(
        source_id="fixture",
        source_event_id="historical-stale",
        chain_id="solana",
        token_address="strategy-token",
        event_time=datetime(2026, 1, 1, 0, 5, 0, tzinfo=timezone.utc),
        observed_at=datetime(2026, 1, 1, 0, 5, 0, tzinfo=timezone.utc),
        price_usd=Decimal("1.01"),
        liquidity_usd=Decimal("20000"),
        data_quality=DataQualityMetadata(issues=[QualityIssue(
            code=DataQualityCode.STALE,
            message="historical source flagged this row stale",
        )]),
    )
    dataset = replace(dataset, events=dataset.events + (stale_historical,))
    candidate = MarketScanner().scan(dataset, DECISION)[0]

    early_entry = EarlyEntryStrategy().evaluate(dataset, token, candidate, DECISION)
    momentum = MomentumStrategy().evaluate(dataset, token, candidate, DECISION)

    assert early_entry.state is SignalState.ENTER
    assert momentum.state is SignalState.ENTER


def test_freshness_boundary_is_inclusive_and_one_second_over_abstains(tmp_path):
    dataset = make_source(tmp_path).load(DECISION)
    token = dataset.tokens[0]
    candidate = MarketScanner(ScannerConfig(stale_after_seconds=30)).scan(dataset, DECISION)[0]
    exact_age = EarlyEntryStrategy(EarlyEntryConfig(max_feature_age_seconds=5))

    assert exact_age.evaluate(dataset, token, candidate, DECISION).state is SignalState.ENTER

    one_second_later = DECISION + timedelta(seconds=1)
    later_candidate = MarketScanner(ScannerConfig(stale_after_seconds=30)).scan(dataset, one_second_later)[0]
    assert exact_age.evaluate(dataset, token, later_candidate, one_second_later).state is SignalState.ABSTAIN


def test_engine_is_deterministic_and_returns_both_independent_strategies(tmp_path):
    dataset = make_source(tmp_path).load(DECISION)
    engine = StrategyEngine()

    first = engine.evaluate(dataset, DECISION)
    second = engine.evaluate(dataset, DECISION)

    assert [signal.strategy_name for signal in first] == ["early_entry", "momentum"]
    assert [signal.model_dump(mode="json") for signal in first] == [
        signal.model_dump(mode="json") for signal in second
    ]


def test_empty_dataset_returns_no_signals(tmp_path):
    dataset = ScanDataset(tokens=(), events=(), coverage_windows=())

    assert StrategyEngine().evaluate(dataset, DECISION) == []


def test_strategy_cli_emits_signals_and_virtual_ledger_report(tmp_path, capsys):
    result = main([
        "--fixture", str(FIXTURE),
        "--database", str(tmp_path / "cli.sqlite3"),
        "--source-id", "fixture",
        "--coverage-start", "2026-01-01T00:00:00Z",
        "--coverage-through", "2026-01-01T00:10:15Z",
        "--decision-time", "2026-01-01T00:09:55Z",
        "--round-trip-cost-bps", "0,200,500",
    ])
    output = json.loads(capsys.readouterr().out)

    assert result == 0
    assert [signal["state"] for signal in output["signals"]] == ["enter", "enter"]
    assert output["evaluation"]["completed_position_count"] == 2
    assert [item["round_trip_cost_bps"] for item in output["evaluation"]["cost_scenarios"]] == [0, 200, 500]
