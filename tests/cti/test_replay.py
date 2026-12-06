import json
from datetime import datetime, timezone
from pathlib import Path

from cti.replay import ingest_fixture, replay_events
from cti.storage.sqlite import SQLiteRepository

FIXTURE = Path(__file__).parents[1] / "fixtures" / "cti_market_events.jsonl"


def test_fixture_ingests_and_replays_deterministically(tmp_path):
    repository = SQLiteRepository(tmp_path / "cti.sqlite3")
    first = ingest_fixture(FIXTURE, repository)
    first_events = replay_events(repository)
    second = ingest_fixture(FIXTURE, repository)
    second_events = replay_events(repository)

    assert (first.accepted, first.duplicates, first.rejected) == (4, 0, 0)
    assert (second.accepted, second.duplicates, second.rejected) == (0, 4, 0)
    assert [event.source_event_id for event in first_events] == [
        "snapshot-a", "snapshot-b", "trade-a"
    ]
    assert [event.model_dump(mode="json") for event in first_events] == [
        event.model_dump(mode="json") for event in second_events
    ]


def test_invalid_fixture_lines_are_audited_and_skipped(tmp_path):
    fixture = tmp_path / "invalid.jsonl"
    fixture.write_text(
        '{"record_type":"market_snapshot","record":{"source_id":"fixture"}}\n'
        'not-json\n'
        '[]\n'
        '{"record_type":"unknown","record":{}}\n',
        encoding="utf-8",
    )
    repository = SQLiteRepository(tmp_path / "cti.sqlite3")
    rejected_at = datetime(2026, 1, 1, tzinfo=timezone.utc)

    summary = ingest_fixture(fixture, repository, rejected_at=rejected_at)

    assert (summary.accepted, summary.duplicates, summary.rejected) == (0, 0, 4)
    assert repository.count_ingest_errors() == 4
    assert replay_events(repository) == []


def test_replay_cutoff_excludes_late_observed_events(tmp_path):
    repository = SQLiteRepository(tmp_path / "cti.sqlite3")
    ingest_fixture(FIXTURE, repository)

    events = replay_events(repository, as_of=datetime(2026, 1, 1, 0, 0, 2, tzinfo=timezone.utc))

    assert [event.source_event_id for event in events] == ["snapshot-a", "snapshot-b"]