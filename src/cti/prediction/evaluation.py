"""Deterministic walk-forward metrics for Phase 4 baselines."""

from dataclasses import dataclass
from decimal import Decimal

from cti.prediction.baselines import PersistenceBaseline, RollingMeanBaseline
from cti.prediction.contracts import ForecastConfig, ForecastState
from cti.schemas import MarketSnapshot


@dataclass(frozen=True)
class EvaluationSummary:
    model_name: str
    emitted: int
    abstained: int
    mae: Decimal | None
    rmse: Decimal | None
    interval_coverage: Decimal | None


def walk_forward_evaluate(
    snapshots: list[MarketSnapshot],
    source_id: str,
    chain_id: str,
    token_address: str,
    config: ForecastConfig | None = None,
) -> list[EvaluationSummary]:
    """Evaluate source-scoped snapshots in chronological walk-forward pairs."""
    settings = config or ForecastConfig()
    eligible = sorted(
        [
            snapshot
            for snapshot in snapshots
            if snapshot.source_id == source_id
            and snapshot.chain_id == chain_id
            and snapshot.token_address == token_address
            and snapshot.price_usd is not None
        ],
        key=lambda snapshot: (snapshot.event_time, snapshot.source_event_id),
    )
    summaries = []
    predictors = [
        PersistenceBaseline(settings),
        RollingMeanBaseline(settings),
    ]
    for predictor in predictors:
        errors: list[Decimal] = []
        covered = 0
        interval_count = 0
        emitted = 0
        abstained = 0

        for index in range(1, len(eligible)):
            origin_snapshot = eligible[index - 1]
            target_snapshot = eligible[index]
            if target_snapshot.observed_at < origin_snapshot.observed_at:
                abstained += 1
                continue
            result = predictor.predict(
                eligible,
                origin_snapshot.observed_at,
                source_id,
                chain_id,
                token_address,
            )
            if result.state is ForecastState.ABSTAIN or result.point_estimate is None:
                abstained += 1
                continue

            emitted += 1
            error = abs(result.point_estimate - target_snapshot.price_usd)
            errors.append(error)
            if result.interval_low is not None and result.interval_high is not None:
                interval_count += 1
                if result.interval_low <= target_snapshot.price_usd <= result.interval_high:
                    covered += 1

        mae = sum(errors, Decimal("0")) / Decimal(len(errors)) if errors else None
        rmse = (
            (sum(error * error for error in errors) / Decimal(len(errors))).sqrt()
            if errors
            else None
        )
        coverage = Decimal(covered) / Decimal(interval_count) if interval_count else None
        summaries.append(
            EvaluationSummary(
                model_name=predictor.model_name,
                emitted=emitted,
                abstained=abstained,
                mae=mae,
                rmse=rmse,
                interval_coverage=coverage,
            )
        )
    return summaries
