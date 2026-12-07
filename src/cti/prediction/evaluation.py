"""Deterministic walk-forward metrics for Phase 4 baselines."""

from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal, localcontext

from cti.prediction.baselines import PersistenceBaseline, RollingMeanBaseline
from cti.prediction.contracts import ForecastConfig, ForecastState
from cti.schemas import MarketSnapshot


@dataclass(frozen=True)
class EvaluationSummary:
    model_name: str
    model_version: str
    config_version: str
    feature_version: str
    horizon_ms: int
    emitted: int
    abstained: int
    missing_targets: int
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
    sequence = sorted(
        [
            snapshot
            for snapshot in snapshots
            if snapshot.source_id == source_id
            and snapshot.chain_id == chain_id
            and snapshot.token_address == token_address
        ],
        key=lambda snapshot: (snapshot.observed_at, snapshot.event_time, snapshot.source_event_id),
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
        missing_targets = 0

        for index, origin_snapshot in enumerate(sequence):
            result = predictor.predict(
                sequence,
                origin_snapshot.observed_at,
                source_id,
                chain_id,
                token_address,
            )
            if result.state is ForecastState.ABSTAIN or result.point_estimate is None:
                abstained += 1
            else:
                emitted += 1
            horizon_time = origin_snapshot.observed_at + timedelta(milliseconds=settings.horizon_ms)
            target_candidates = sorted(
                sequence[index + 1:],
                key=lambda snapshot: (snapshot.event_time, snapshot.source_event_id),
            )
            target_snapshot = next(
                (
                    snapshot
                    for snapshot in target_candidates
                    if snapshot.event_time >= horizon_time
                    and snapshot.observed_at > origin_snapshot.observed_at
                    and snapshot.event_time <= snapshot.observed_at
                ),
                None,
            )
            if target_snapshot is None:
                missing_targets += 1
                continue
            if target_snapshot.price_usd is None:
                missing_targets += 1
                continue
            if result.state is ForecastState.ABSTAIN or result.point_estimate is None:
                continue
            error = abs(result.point_estimate - target_snapshot.price_usd)
            errors.append(error)
            if result.interval_low is not None and result.interval_high is not None:
                interval_count += 1
                if result.interval_low <= target_snapshot.price_usd <= result.interval_high:
                    covered += 1

        with localcontext() as context:
            context.prec = 28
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
                model_version=predictor.model_version,
                config_version=settings.fingerprint,
                feature_version="market-snapshot-price-v1",
                horizon_ms=settings.horizon_ms,
                emitted=emitted,
                abstained=abstained,
                missing_targets=missing_targets,
                mae=mae,
                rmse=rmse,
                interval_coverage=coverage,
            )
        )
    return summaries
