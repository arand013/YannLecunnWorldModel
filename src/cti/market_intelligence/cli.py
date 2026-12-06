"""Command-line fixture scanner for offline market intelligence."""

import argparse
import json
from datetime import datetime, timezone
from typing import Sequence

from cti.config import CTIConfig
from cti.logging import configure_logging
from cti.market_intelligence.scanner import MarketScanner, ScannerConfig
from cti.market_intelligence.source import CoverageWindow, FixtureMarketDataSource
from cti.storage.sqlite import SQLiteRepository


def _parse_aware_datetime(value: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise argparse.ArgumentTypeError("timestamp must be ISO-8601") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise argparse.ArgumentTypeError("timestamp must include a timezone")
    return parsed.astimezone(timezone.utc)


def main(argv: Sequence[str] | None = None) -> int:
    config = CTIConfig.from_env()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixture", required=True, help="Phase 1 JSONL fixture file")
    parser.add_argument("--database", default=str(config.database_path))
    parser.add_argument("--source-id", default="fixture")
    parser.add_argument("--coverage-start", required=True, type=_parse_aware_datetime)
    parser.add_argument("--coverage-through", required=True, type=_parse_aware_datetime)
    parser.add_argument("--as-of", required=True, type=_parse_aware_datetime)
    parser.add_argument("--trade-window-seconds", type=int, default=300)
    parser.add_argument("--stale-after-seconds", type=int, default=int(config.stale_after_seconds))
    args = parser.parse_args(argv)

    configure_logging(config.log_level)
    repository = SQLiteRepository(args.database, config.stale_after_seconds)
    coverage = CoverageWindow(
        source_id=args.source_id,
        available_from=args.coverage_start,
        complete_through=args.coverage_through,
    )
    source = FixtureMarketDataSource(args.fixture, repository, [coverage])
    dataset = source.load(args.as_of)
    scanner = MarketScanner(ScannerConfig(
        trade_window_seconds=args.trade_window_seconds,
        stale_after_seconds=args.stale_after_seconds,
    ))
    candidates = scanner.scan(dataset, args.as_of)
    print(json.dumps({
        "as_of": args.as_of.isoformat(),
        "candidate_count": len(candidates),
        "candidates": [candidate.model_dump(mode="json") for candidate in candidates],
    }, sort_keys=True))
    return 0