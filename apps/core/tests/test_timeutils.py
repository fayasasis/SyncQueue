from datetime import UTC, datetime, timedelta

from apps.core.timeutils import from_ms, ms_between, to_ms


def test_timestamp_helpers_round_trip_milliseconds():
    original = datetime(2026, 11, 23, 12, 34, 56, 789000, tzinfo=UTC)

    assert from_ms(to_ms(original)) == original


def test_to_ms_preserves_none():
    assert to_ms(None) is None


def test_ms_between_returns_signed_milliseconds():
    start = datetime(2026, 1, 1, tzinfo=UTC)

    assert ms_between(start, start + timedelta(milliseconds=125)) == 125
    assert ms_between(start + timedelta(milliseconds=125), start) == -125
