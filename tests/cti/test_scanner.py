import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

from cti.market_intelligence import (
    CoverageWindow,
    FixtureMarketDataSource,
    MarketScanner,
    ScannerConfig,
    SQLiteMarketDataSource,
)
from cti.market_intelligence.cli import main
from cti.schemas import DataQualityCode, DataQualityMetadata, MarketSnapshot, QualityIssue, TokenIdentity, TradeEvent
from cti.storage.sqlite import SQLiteRepository

FIXTURE = Path(__file__).parents[1] / "fixtures" / "cti_market_events.jsonl"
AS_OF = datetime(2026, 1, 1, 0, 0, 3, tzinfo=timezone.utc)
WINDOW_START = AS_OF - timedelta(seconds=3)


def coverage(start=WINDOW_START, end=AS_OF):
    return CoverageWindow(source_id="fixture", available_from=start, complete_through=end)


def test_fixture_source_scans_documented_features_and_activity_score(tmp_path):
    repository = SQLiteRepository(tmp_path / "cti.sqlite3")
    source = FixtureMarketDataSource(FIXTURE, repository, [coverage()])
    dataset = source.load(AS_OF)

    results = MarketScanner(ScannerConfig(trade_window_seconds=3)).scan(dataset, AS_OF)

    assert len(results) == 1
    candidate = results[0]
    assert (candidate.source_id, candidate.chain_id, candidate.token_address) == (
        "fixture", "solana", "token-1"
    )
    assert candidate.price_usd == Decimal("0.25")
    assert candidate.market_cap_usd == Decimal("25000")
    assert candidate.liquidity_usd == Decimal("5000")
    assert candidate.volume_24h_usd == Decimal("1000")
    assert candidate.latest_snapshot_event_time == datetime(2026, 1, 1, 0, 0, 2, tzinfo=timezone.utc)
    assert candidate.latest_snapshot_observed_at == datetime(2026, 1, 1, 0, 0, 2, tzinfo=timezone.utc)
    assert (candidate.trade_count, candidate.buy_count, candidate.sell_count) == (1, 1, 0)
    assert candidate.latest_trade_event_time == datetime(2026, 1, 1, 0, 0, 2, tzinfo=timezone.utc)
    assert candidate.latest_trade_observed_at == datetime(2026, 1, 1, 0, 0, 3, tzinfo=timezone.utc)
    assert candidate.activity_score == 1
    assert "activity score = 1 observed trades in the preceding 3s" == candidate.score_explanation
    assert any("out_of_order" in warning for warning in candidate.quality_warnings)


def test_incomplete_coverage_never_becomes_zero_activity(tmp_path):
    repository = SQLiteRepository(tmp_path / "cti.sqlite3")
    source = FixtureMarketDataSource(
        FIXTURE,
        repository,
        [coverage(start=WINDOW_START + timedelta(seconds=1))],
    )

    candidate = MarketScanner(ScannerConfig(trade_window_seconds=3)).scan(source.load(AS_OF), AS_OF)[0]

    assert candidate.coverage_complete is False
    assert candidate.trade_count is None
    assert candidate.activity_score is None
    assert "trade_activity_coverage" in candidate.missing_fields
    assert "trade_activity_coverage_does_not_cover_full_window" in candidate.quality_warnings


def test_late_observed_trade_is_excluded_at_decision_time(tmp_path):
    repository = SQLiteRepository(tmp_path / "cti.sqlite3")
    earlier_decision = AS_OF - timedelta(seconds=1)
    source = FixtureMarketDataSource(
        FIXTURE,
        repository,
        [coverage(start=earlier_decision - timedelta(seconds=3))],
    )

    candidate = MarketScanner(ScannerConfig(trade_window_seconds=3)).scan(
        source.load(earlier_decision), earlier_decision
    )[0]

    assert candidate.latest_trade_event_time is None
    assert candidate.trade_count == 0
    assert candidate.activity_score == 0


def test_stale_snapshot_is_visible_but_candidate_is_unranked(tmp_path):
    repository = SQLiteRepository(tmp_path / "cti.sqlite3")
    source = FixtureMarketDataSource(
        FIXTURE,
        repository,
        [coverage(start=AS_OF - timedelta(seconds=10), end=AS_OF + timedelta(seconds=10))],
    )
    later_decision = AS_OF + timedelta(seconds=10)

    candidate = MarketScanner(
        ScannerConfig(trade_window_seconds=10, stale_after_seconds=2)
    ).scan(source.load(later_decision), later_decision)[0]

    assert candidate.price_usd == Decimal("0.25")
    assert candidate.activity_score is None
    assert "latest_snapshot_is_stale_at_decision_time" in candidate.quality_warnings


def test_persisted_stale_quality_flag_prevents_ranking(tmp_path):
    repository = SQLiteRepository(tmp_path / "cti.sqlite3")
    repository.store_token(TokenIdentity(
        source_id="fixture", chain_id="solana", address="token-1",
        first_seen_at=WINDOW_START, observed_at=WINDOW_START,
    ))
    repository.store_snapshot(MarketSnapshot(
        source_id="fixture", source_event_id="stale-snapshot", chain_id="solana",
        token_address="token-1", event_time=AS_OF, observed_at=AS_OF,
        price_usd=Decimal("1"), liquidity_usd=Decimal("10"),
        data_quality=DataQualityMetadata(issues=[QualityIssue(
            code=DataQualityCode.STALE, message="source marked stale"
        )]),
    ))
    source = SQLiteMarketDataSource(repository, [coverage()])

    candidate = MarketScanner(ScannerConfig(trade_window_seconds=3)).scan(source.load(AS_OF), AS_OF)[0]

    assert candidate.activity_score is None
    assert "stale:source marked stale" in candidate.quality_warnings


def test_tied_scores_use_liquidity_then_stable_identity(tmp_path):
    repository = SQLiteRepository(tmp_path / "cti.sqlite3")
    tokens = [
        TokenIdentity(
            source_id="fixture", chain_id="solana", address=address,
            first_seen_at=WINDOW_START, observed_at=WINDOW_START,
        )
        for address in ("token-b", "token-a", "token-c")
    ]
    for token in tokens:
        repository.store_token(token)
    for address, liquidity in (("token-b", "10"), ("token-a", "10"), ("token-c", "20")):
        repository.store_snapshot(MarketSnapshot(
            source_id="fixture", source_event_id=f"snapshot-{address}", chain_id="solana",
            token_address=address, event_time=AS_OF, observed_at=AS_OF,
            price_usd=Decimal("1"), liquidity_usd=Decimal(liquidity),
        ))
        repository.store_trade_event(TradeEvent(
            source_id="fixture", source_event_id=f"trade-{address}", transaction_id=f"tx-{address}",
            chain_id="solana", token_address=address, event_time=AS_OF, observed_at=AS_OF,
            side="buy", quantity_tokens=Decimal("1"), notional_usd=Decimal("1"),
        ))
    source = SQLiteMarketDataSource(
        repository,
        [coverage(start=AS_OF - timedelta(seconds=300))],
    )

    results = MarketScanner(ScannerConfig(trade_window_seconds=3)).scan(source.load(AS_OF), AS_OF)

    assert [candidate.token_address for candidate in results] == ["token-c", "token-a", "token-b"]
    assert [candidate.activity_score for candidate in results] == [1, 1, 1]


def test_empty_event_coverage_produces_unranked_candidate(tmp_path):
    repository = SQLiteRepository(tmp_path / "cti.sqlite3")
    repository.store_token(TokenIdentity(
        source_id="fixture", chain_id="solana", address="empty-token",
        first_seen_at=WINDOW_START, observed_at=WINDOW_START,
    ))
    source = SQLiteMarketDataSource(
        repository,
        [coverage(start=AS_OF - timedelta(seconds=300))],
    )

    candidate = MarketScanner().scan(source.load(AS_OF), AS_OF)[0]

    assert candidate.trade_count == 0
    assert candidate.activity_score is None
    assert candidate.price_usd is None
    assert "no_snapshot_available_as_of_decision_time" in candidate.quality_warnings


def test_cli_runs_fixture_and_emits_candidate_json(tmp_path, capsys):
    database = tmp_path / "scanner.sqlite3"

    result = main([
        "--fixture", str(FIXTURE),
        "--database", str(database),
        "--source-id", "fixture",
        "--coverage-start", "2026-01-01T00:00:00Z",
        "--coverage-through", "2026-01-01T00:00:03Z",
        "--as-of", "2026-01-01T00:00:03Z",
        "--trade-window-seconds", "3",
    ])
    output = json.loads(capsys.readouterr().out)

    assert result == 0
    assert output["candidate_count"] == 1
    assert output["candidates"][0]["activity_score"] == 1