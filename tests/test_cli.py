from __future__ import annotations

from datetime import UTC, datetime

from energy_pipeline.cli import parse_datetime


def test_parse_date_defaults_to_utc_midnight() -> None:
    assert parse_datetime("2025-01-01") == datetime(2025, 1, 1, tzinfo=UTC)


def test_parse_datetime_normalizes_offset_to_utc() -> None:
    assert parse_datetime("2025-01-01T03:00:00+03:00") == datetime(2025, 1, 1, tzinfo=UTC)
