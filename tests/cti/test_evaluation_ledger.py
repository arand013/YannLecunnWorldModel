from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import pytest
from pydantic import ValidationError

from cti.evaluation import EvaluationLedger, EvaluationLedgerConfig
from cti.market_intelligence import CoverageWindow, FixtureMarketDataSource
from cti.storage.sqlite import SQLiteRepository
from cti.strategies import StrategyEngine

FIXTURE = Path(__file__).parents[1] / "fixtures" / "cti_strategy_events.jsonl"
DECISION = datetime(2026, 1, 1, 0, 9, 55, tzinfo=timezone.utc)
END = datetime(2026, 1, 1, 0, 10, 15, tzinfo=timezone.utc)


def load_dataset(tmp_path):
    repository = SQLiteRepository(tmp_path / "ledger.sqlite3")
    coverage = CoverageWindow(
        source_id="fixture",
        available_from=datetime(2026, 1, 1, tzinfo=timezone.utc),
        complete_through=END,
    )
    source = FixtureMarketDataSource(FIXTURE, repository, [coverage])
    return source.load(END)


def test_ledger_uses_only_post_signal_snapshots_and_reports_cost_sensitivity(tmp_path):
    dataset = load_dataset(tmp_path)
    signals = StrategyEngine().evaluate(dataset, DECISION)

    report = EvaluationLedger().evaluate(signals, dataset.events)

    assert report.signal_count == 2
    assert report.entry_signal_count == 2
    assert report.completed_position_count == 2
    assert report.no_entry_snapshot_count == 0
    assert report.open_position_count == 0
    assert report.total_exposure_seconds == 30
    assert [summary.strategy_name for summary in report.strategy_summaries] == ["early_entry", "momentum"]
    assert all(summary.signal_count == 1 for summary in report.strategy_summaries)
    assert all(summary.completed_position_count == 1 for summary in report.strategy_summaries)
    for position in report.positions:
        assert position.status == "closed"
        assert position.entry_event_id == "entry-snapshot"
        assert position.exit_event_id == "stop-snapshot"
        assert position.exit_reason == "stop_loss"
        assert position.entry_event_time > position.signal_time
        assert position.entry_observed_at >= position.signal_time
        assert position.gross_return_pct == Decimal("-9.523809523809523809523809524")
        assert position.net_pnl_usd_by_cost_bps["200"] == Decimal("-11.52380952380952380952380952")

    assert [scenario.round_trip_cost_bps for scenario in report.cost_scenarios] == [0, 200, 500]
    assert all(scenario.losses == 2 for scenario in report.cost_scenarios)
    assert all(scenario.breakevens == 0 for scenario in report.cost_scenarios)
    assert all(scenario.average_win_usd is None for scenario in report.cost_scenarios)
    assert abs(
        report.cost_scenarios[0].average_loss_usd - Decimal("-9.523809523809523809523809524")
    ) < Decimal("1e-24")
    assert report.cost_scenarios[0].net_pnl_usd > report.cost_scenarios[1].net_pnl_usd
    assert report.cost_scenarios[1].net_pnl_usd > report.cost_scenarios[2].net_pnl_usd


def test_ledger_does_not_invent_entry_or_exit_snapshot(tmp_path):
    dataset = load_dataset(tmp_path)
    signals = StrategyEngine().evaluate(dataset, DECISION)
    signals_without_future_snapshots = [
        signal.model_copy(update={"decision_time": END})
        for signal in signals
    ]

    no_entry = EvaluationLedger().evaluate(signals_without_future_snapshots, dataset.events)
    assert no_entry.no_entry_snapshot_count == 2
    assert all(position.entry_price_usd is None for position in no_entry.positions)

    earlier_signals = StrategyEngine().evaluate(dataset, DECISION)
    no_exit_events = [
        event for event in dataset.events
        if getattr(event, "source_event_id", None) != "stop-snapshot"
    ]
    no_exit = EvaluationLedger().evaluate(earlier_signals, no_exit_events)
    assert no_exit.open_position_count == 2
    assert all(position.exit_price_usd is None for position in no_exit.positions)


def test_ledger_applies_per_strategy_cooldown(tmp_path):
    dataset = load_dataset(tmp_path)
    early_entry = StrategyEngine().evaluate(dataset, DECISION)[0]
    second_signal = early_entry.model_copy(update={
        "decision_time": datetime(2026, 1, 1, 0, 10, 15, 500000, tzinfo=timezone.utc),
    })

    report = EvaluationLedger().evaluate([early_entry, second_signal], dataset.events)

    assert report.completed_position_count == 1
    assert report.suppressed_signal_count == 1
    assert report.positions[1].status == "suppressed_cooldown"


def test_ledger_respects_max_hold_and_stale_snapshot_gap(tmp_path):
    dataset = load_dataset(tmp_path)
    signal = StrategyEngine().evaluate(dataset, DECISION)[0]

    max_hold = EvaluationLedger(EvaluationLedgerConfig(
        stop_loss_pct=Decimal("50"),
        max_hold_seconds=5,
        max_snapshot_gap_seconds=30,
    )).evaluate([signal], dataset.events)
    stale_gap = EvaluationLedger(EvaluationLedgerConfig(
        stop_loss_pct=Decimal("50"),
        max_hold_seconds=600,
        max_snapshot_gap_seconds=5,
    )).evaluate([signal], dataset.events)

    assert max_hold.positions[0].exit_reason == "max_hold"
    assert stale_gap.positions[0].exit_reason == "stale_data_gap"


def test_ledger_triggers_at_exact_stop_and_max_hold_boundaries(tmp_path):
    dataset = load_dataset(tmp_path)
    signal = StrategyEngine().evaluate(dataset, DECISION)[0]
    exact_stop_events = [
        event.model_copy(update={"price_usd": Decimal("0.966")})
        if getattr(event, "source_event_id", None) == "stop-snapshot"
        else event
        for event in dataset.events
    ]
    exact_stop = EvaluationLedger(EvaluationLedgerConfig(stop_loss_pct=Decimal("8"))).evaluate(
        [signal], exact_stop_events
    )
    hold_boundary_snapshot = next(
        event.model_copy(update={
            "source_event_id": "hold-boundary",
            "event_time": datetime(2026, 1, 1, 0, 20, 0, tzinfo=timezone.utc),
            "observed_at": datetime(2026, 1, 1, 0, 20, 0, tzinfo=timezone.utc),
            "price_usd": Decimal("1.04"),
        })
        for event in dataset.events
        if getattr(event, "source_event_id", None) == "entry-snapshot"
    )
    exact_hold = EvaluationLedger(EvaluationLedgerConfig(
        max_hold_seconds=600,
        max_snapshot_gap_seconds=600,
        stop_loss_pct=Decimal("50"),
    )).evaluate([signal], [*dataset.events, hold_boundary_snapshot])

    assert exact_stop.positions[0].gross_return_pct == Decimal("-8")
    assert exact_stop.positions[0].exit_reason == "stop_loss"
    assert exact_hold.positions[0].exit_event_time == datetime(2026, 1, 1, 0, 20, 0, tzinfo=timezone.utc)
    assert exact_hold.positions[0].exit_reason == "max_hold"


def test_ledger_allows_signal_at_exact_cooldown_boundary(tmp_path):
    dataset = load_dataset(tmp_path)
    first_signal = StrategyEngine().evaluate(dataset, DECISION)[0]
    boundary_signal = first_signal.model_copy(update={
        "decision_time": datetime(2026, 1, 1, 0, 11, 15, tzinfo=timezone.utc),
    })

    report = EvaluationLedger().evaluate([first_signal, boundary_signal], dataset.events)

    assert report.positions[1].status == "no_entry_snapshot"


def test_ledger_config_rejects_invalid_cost_scenarios():
    with pytest.raises(ValidationError):
        EvaluationLedgerConfig(round_trip_cost_bps=(0, -1))
    with pytest.raises(ValidationError):
        EvaluationLedgerConfig(round_trip_cost_bps=(100, 100))
