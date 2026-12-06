"""Configurable, offline CTI strategy baselines."""

from .contracts import (
    EarlyEntryConfig,
    MomentumConfig,
    SignalState,
    StrategySignal,
)
from .baselines import EarlyEntryStrategy, MomentumStrategy, StrategyEngine

__all__ = [
    "EarlyEntryConfig",
    "EarlyEntryStrategy",
    "MomentumConfig",
    "MomentumStrategy",
    "SignalState",
    "StrategyEngine",
    "StrategySignal",
    "StrategySignal",
]