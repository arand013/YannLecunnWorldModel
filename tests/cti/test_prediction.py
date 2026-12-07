from datetime import datetime, timedelta, timezone
from decimal import Decimal

from cti.prediction import (
    ForecastConfig,
    ForecastState,
    PersistenceBaseline,
    RollingMeanBaseline,
    walk_forward_evaluate,
)
from cti.schemas import MarketSnapshot


UTC = timezone.utc
START = datetime(2026, 1, 1, tzinfo=UTC)


def snapshot(
    minute: int,
    price: str,
    *,
    source_id: str = "source-a",
    observed_at: datetime | None = None,
) -> MarketSnapshot:
    event_time = START + timedelta(minutes=minute)
    return MarketSnapshot(
        source_id=source_id,
        source_event_id=f"{source_id}-{minute}",
        chain_id="solana",
        token_address="address",
        event_time=event_time,
        observed_at=observed_at or event_time,
        price_usd=Decimal(price),
    )


def test_persistence_excludes_future_and_other_source_snapshots():
    future = snapshot(2, "30", observed_at=START + timedelta(minutes=3))
    other = snapshot(1, "999", source_id="source-b")
    visible = snapshot(1, "20")

    result = PersistenceBaseline().predict(
        [future, other, visible],
        START + timedelta(minutes=2),
        "source-a",
        "solana",
        "address",
    )

    assert result.state is ForecastState.PREDICT
    assert result.point_estimate == Decimal("20")


def test_persistence_abstains_when_feature_is_stale():
    old = snapshot(0, "20")
    result = PersistenceBaseline(
        ForecastConfig(max_feature_age_seconds=30)
    ).predict(
        [old],
        START + timedelta(minutes=2),
        "source-a",
        "solana",
        "address",
    )

    assert result.state is ForecastState.ABSTAIN
    assert "stale_feature" in result.reason_codes


def test_rolling_mean_uses_only_visible_lookback():
    snapshots = [snapshot(0, "10"), snapshot(1, "20"), snapshot(2, "40", observed_at=START + timedelta(minutes=3))]

    result = RollingMeanBaseline(
        ForecastConfig(lookback_snapshots=2)
    ).predict(
        snapshots,
        START + timedelta(minutes=2),
        "source-a",
        "solana",
        "address",
    )

    assert result.state is ForecastState.PREDICT
    assert result.point_estimate == Decimal("15")
    assert result.interval_low == Decimal("5")
    assert result.interval_high == Decimal("25")


def test_walk_forward_evaluation_is_chronological_and_scoped():
    snapshots = [
        snapshot(0, "10"),
        snapshot(1, "20"),
        snapshot(2, "30"),
        snapshot(1, "999", source_id="source-b"),
    ]

    summaries = walk_forward_evaluate(
        snapshots,
        "source-a",
        "solana",
        "address",
    )

    assert [summary.model_name for summary in summaries] == ["persistence", "rolling_mean"]
    assert summaries[0].emitted == 3
    assert summaries[1].emitted == 2


def test_future_event_time_is_not_used_as_feature():
    visible = snapshot(1, "20")
    future_event = snapshot(10, "50", observed_at=START + timedelta(minutes=2))

    result = PersistenceBaseline().predict(
        [visible, future_event],
        START + timedelta(minutes=2),
        "source-a",
        "solana",
        "address",
    )

    assert result.point_estimate == Decimal("20")


def test_horizon_controls_evaluation_target():
    snapshots = [
        snapshot(0, "10"),
        snapshot(1, "20"),
        snapshot(3, "30"),
    ]

    summaries = walk_forward_evaluate(
        snapshots,
        "source-a",
        "solana",
        "address",
        ForecastConfig(horizon_ms=60000),
    )

    assert summaries[0].emitted == 3
    assert summaries[1].emitted == 2
    persistence = summaries[0]
    rolling = summaries[1]
    assert persistence.mae == Decimal("10")
    assert persistence.rmse == Decimal("10")
    assert persistence.interval_coverage == Decimal("0")
    assert rolling.mae == Decimal("15")
    assert rolling.interval_coverage == Decimal("0")


def test_missing_target_is_reported_separately():
    snapshots = [
        snapshot(0, "10"),
        MarketSnapshot(
            source_id="source-a",
            source_event_id="missing",
            chain_id="solana",
            token_address="address",
            event_time=START + timedelta(minutes=1),
            observed_at=START + timedelta(minutes=1),
            price_usd=None,
        ),
        snapshot(2, "30"),
    ]

    summaries = walk_forward_evaluate(
        snapshots,
        "source-a",
        "solana",
        "address",
        ForecastConfig(horizon_ms=60000),
    )

    assert all(summary.missing_targets >= 1 for summary in summaries)


def test_late_arrival_with_old_event_time_is_stale():
    old_event = MarketSnapshot(
        source_id="source-a",
        source_event_id="late",
        chain_id="solana",
        token_address="address",
        event_time=START,
        observed_at=START + timedelta(minutes=10),
        price_usd=Decimal("20"),
    )

    result = PersistenceBaseline(
        ForecastConfig(max_feature_age_seconds=300)
    ).predict(
        [old_event],
        START + timedelta(minutes=10),
        "source-a",
        "solana",
        "address",
    )

    assert result.state is ForecastState.ABSTAIN
    assert "stale_feature" in result.reason_codes


def test_conflicting_duplicate_identity_abstains():
    first = snapshot(1, "20")
    conflicting = snapshot(1, "99")

    result = PersistenceBaseline().predict(
        [first, conflicting],
        START + timedelta(minutes=2),
        "source-a",
        "solana",
        "address",
    )

    assert result.state is ForecastState.ABSTAIN
    assert "duplicate_conflict" in result.reason_codes


def test_future_duplicate_conflict_does_not_affect_early_origin():
    future = snapshot(10, "99", observed_at=START + timedelta(minutes=10))
    visible = snapshot(1, "20")

    result = PersistenceBaseline().predict(
        [visible, future],
        START + timedelta(minutes=2),
        "source-a",
        "solana",
        "address",
    )

    assert result.state is ForecastState.PREDICT
    assert result.point_estimate == Decimal("20")


def test_evaluation_selects_target_by_event_time_not_arrival_order():
    later_event = snapshot(3, "30", observed_at=START + timedelta(minutes=3))
    earlier_event = snapshot(2, "20", observed_at=START + timedelta(minutes=4))

    summaries = walk_forward_evaluate(
        [later_event, earlier_event, snapshot(0, "10", observed_at=START)],
        "source-a",
        "solana",
        "address",
        ForecastConfig(horizon_ms=60000),
    )

    assert summaries[0].emitted >= 1
