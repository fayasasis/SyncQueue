from datetime import UTC, datetime, timedelta

from django.utils import timezone


def now() -> datetime:
    return timezone.now()


def to_ms(dt: datetime | None) -> int | None:
    return None if dt is None else int(dt.timestamp() * 1000)


def from_ms(ms: int) -> datetime:
    return datetime.fromtimestamp(ms / 1000, tz=UTC)


def ms_between(a: datetime, b: datetime) -> int:
    return int((b - a) / timedelta(milliseconds=1))
