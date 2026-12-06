"""Environment-based CTI configuration with non-secret defaults."""

import logging
import math
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping


@dataclass(frozen=True)
class CTIConfig:
    database_path: Path = Path("results/cti.sqlite3")
    stale_after_seconds: float = 300.0
    log_level: str = "INFO"

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> "CTIConfig":
        values = os.environ if environ is None else environ
        database_path = Path(values.get("CTI_DATABASE_PATH", "results/cti.sqlite3"))

        try:
            stale_after_seconds = float(values.get("CTI_STALE_AFTER_SECONDS", "300"))
        except ValueError as exc:
            raise ValueError("CTI_STALE_AFTER_SECONDS must be a positive number") from exc
        if not math.isfinite(stale_after_seconds) or stale_after_seconds <= 0:
            raise ValueError("CTI_STALE_AFTER_SECONDS must be a positive number")

        log_level = values.get("CTI_LOG_LEVEL", "INFO").upper()
        if log_level not in logging.getLevelNamesMapping():
            raise ValueError("CTI_LOG_LEVEL must be a standard logging level")

        return cls(database_path, stale_after_seconds, log_level)