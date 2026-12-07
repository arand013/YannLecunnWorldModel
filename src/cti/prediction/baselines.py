"""Deterministic persistence and rolling price baselines."""

from datetime import datetime, timedelta
from decimal import Decimal, localcontext

from cti.prediction.contracts import (
    ForecastConfig,
    ForecastResult,
    ForecastState,
)
from cti.schemas import MarketSnapshot


class PersistenceBaseline:
    model_name = "persistence"
    model_version = "persistence-v1"

    def __init__(self, config: ForecastConfig | None = None) -> None:
        self.config = config or ForecastConfig()

    def predict(
        self,
        snapshots: list[MarketSnapshot],
        prediction_origin: datetime,
        source_id: str,
        chain_id: str,
        token_address: str,
    ) -> ForecastResult:
        eligible = [
            snapshot
            for snapshot in snapshots
            if snapshot.source_id == source_id
            and snapshot.chain_id == chain_id
            and snapshot.token_address == token_address
            and snapshot.event_time <= prediction_origin
            and snapshot.observed_at <= prediction_origin
            and snapshot.event_time <= snapshot.observed_at
            and snapshot.price_usd is not None
        ]
        eligible.sort(key=lambda snapshot: (snapshot.event_time, snapshot.source_event_id))
        if self._duplicate_conflict(eligible, source_id, chain_id, token_address):
            return self._abstain(source_id, chain_id, token_address, prediction_origin, "duplicate_conflict")
        deduplicated: dict[str, MarketSnapshot] = {}
        for snapshot in eligible:
            deduplicated[snapshot.source_event_id] = snapshot
        eligible = list(deduplicated.values())
        eligible.sort(key=lambda snapshot: (snapshot.event_time, snapshot.source_event_id))
        if not eligible:
            return self._abstain(source_id, chain_id, token_address, prediction_origin, "missing_price")

        latest = eligible[-1]
        feature_age = prediction_origin - latest.observed_at
        event_age = prediction_origin - latest.event_time
        if feature_age > timedelta(seconds=self.config.max_feature_age_seconds) or event_age > timedelta(seconds=self.config.max_feature_age_seconds):
            return self._abstain(source_id, chain_id, token_address, prediction_origin, "stale_feature")

        point = latest.price_usd
        return self._predict(source_id, chain_id, token_address, prediction_origin, point)

    def _predict(
        self,
        source_id: str,
        chain_id: str,
        token_address: str,
        origin: datetime,
        point: Decimal,
    ) -> ForecastResult:
        return ForecastResult(
            model_name=self.model_name,
            model_version=self.model_version,
            config_version=self.config.fingerprint,
            source_id=source_id,
            chain_id=chain_id,
            token_address=token_address,
            prediction_origin=origin,
            horizon_ms=self.config.horizon_ms,
            state=ForecastState.PREDICT,
            point_estimate=point,
            interval_low=point,
            interval_high=point,
            reason_codes=["latest_visible_price"],
        )

    def _abstain(
        self,
        source_id: str,
        chain_id: str,
        token_address: str,
        origin: datetime,
        reason: str,
    ) -> ForecastResult:
        return ForecastResult(
            model_name=self.model_name,
            model_version=self.model_version,
            config_version=self.config.fingerprint,
            source_id=source_id,
            chain_id=chain_id,
            token_address=token_address,
            prediction_origin=origin,
            horizon_ms=self.config.horizon_ms,
            state=ForecastState.ABSTAIN,
            reason_codes=[reason],
        )

    @staticmethod
    def _duplicate_conflict(
        snapshots: list[MarketSnapshot],
        source_id: str,
        chain_id: str,
        token_address: str,
    ) -> bool:
        identities: dict[str, tuple[datetime, datetime, Decimal | None]] = {}
        for snapshot in snapshots:
            if (
                snapshot.source_id != source_id
                or snapshot.chain_id != chain_id
                or snapshot.token_address != token_address
            ):
                continue
            identity = (snapshot.event_time, snapshot.observed_at, snapshot.price_usd)
            previous = identities.setdefault(snapshot.source_event_id, identity)
            if previous != identity:
                return True
        return False


class RollingMeanBaseline(PersistenceBaseline):
    model_name = "rolling_mean"
    model_version = "rolling_mean-v1"

    def predict(
        self,
        snapshots: list[MarketSnapshot],
        prediction_origin: datetime,
        source_id: str,
        chain_id: str,
        token_address: str,
    ) -> ForecastResult:
        eligible = [
            snapshot
            for snapshot in snapshots
            if snapshot.source_id == source_id
            and snapshot.chain_id == chain_id
            and snapshot.token_address == token_address
            and snapshot.event_time <= prediction_origin
            and snapshot.observed_at <= prediction_origin
            and snapshot.event_time <= snapshot.observed_at
            and snapshot.price_usd is not None
        ]
        eligible.sort(key=lambda snapshot: (snapshot.event_time, snapshot.source_event_id))
        if self._duplicate_conflict(eligible, source_id, chain_id, token_address):
            return self._abstain(source_id, chain_id, token_address, prediction_origin, "duplicate_conflict")
        if not eligible:
            return self._abstain(source_id, chain_id, token_address, prediction_origin, "missing_price")
        deduplicated: dict[str, MarketSnapshot] = {}
        for snapshot in eligible:
            deduplicated[snapshot.source_event_id] = snapshot
        eligible = list(deduplicated.values())
        eligible.sort(key=lambda snapshot: (snapshot.event_time, snapshot.source_event_id))
        if len(eligible) < 2:
            return self._abstain(source_id, chain_id, token_address, prediction_origin, "insufficient_history")

        recent = eligible[-self.config.lookback_snapshots:]
        feature_age = prediction_origin - recent[-1].observed_at
        event_age = prediction_origin - recent[-1].event_time
        recent_too_old = any(
            prediction_origin - snapshot.event_time
            > timedelta(seconds=self.config.max_feature_age_seconds)
            for snapshot in recent
        )
        if (
            feature_age > timedelta(seconds=self.config.max_feature_age_seconds)
            or event_age > timedelta(seconds=self.config.max_feature_age_seconds)
            or recent_too_old
        ):
            return self._abstain(source_id, chain_id, token_address, prediction_origin, "stale_feature")

        prices = [snapshot.price_usd for snapshot in recent if snapshot.price_usd is not None]
        with localcontext() as context:
            context.prec = 28
            point = sum(prices, Decimal("0")) / Decimal(len(prices))
            spread = max(prices) - min(prices)
            low = max(Decimal("0"), point - spread)
            high = point + spread
        return ForecastResult(
            model_name=self.model_name,
            model_version=self.model_version,
            config_version=self.config.fingerprint,
            source_id=source_id,
            chain_id=chain_id,
            token_address=token_address,
            prediction_origin=prediction_origin,
            horizon_ms=self.config.horizon_ms,
            state=ForecastState.PREDICT,
            point_estimate=point,
            interval_low=low,
            interval_high=high,
            reason_codes=["rolling_visible_prices"],
        )
