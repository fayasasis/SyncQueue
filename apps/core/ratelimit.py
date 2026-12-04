"""MySQL-backed token buckets shared by every Gunicorn worker (ADR-05)."""

from dataclasses import dataclass

from django.conf import settings
from django.db import IntegrityError, transaction

from apps.core.models import ApiRateBucket
from apps.core.timeutils import now


@dataclass(frozen=True)
class BucketSpec:
    key: str
    capacity: float
    refill_per_s: float
    day_limit: int | None = None


def _acquire(spec: BucketSpec, cost: float) -> bool:
    with transaction.atomic():
        t = now()
        bucket, _ = ApiRateBucket.objects.select_for_update().get_or_create(
            key=spec.key,
            defaults={
                "tokens": spec.capacity,
                "capacity": spec.capacity,
                "refill_per_s": spec.refill_per_s,
                "updated_at": t,
                "day": t.date(),
                "day_limit": spec.day_limit,
            },
        )
        elapsed = max((t - bucket.updated_at).total_seconds(), 0.0)
        bucket.tokens = min(spec.capacity, bucket.tokens + elapsed * spec.refill_per_s)
        bucket.capacity, bucket.refill_per_s, bucket.day_limit = (
            spec.capacity,
            spec.refill_per_s,
            spec.day_limit,
        )
        bucket.updated_at = t
        if bucket.day != t.date():
            bucket.day, bucket.day_count = t.date(), 0
        ok = bucket.tokens >= cost and (
            spec.day_limit is None or bucket.day_count + cost <= spec.day_limit
        )
        if ok:
            bucket.tokens -= cost
            bucket.day_count += int(cost)
        bucket.save()
        return ok


def try_acquire(spec: BucketSpec, cost: float = 1.0) -> bool:
    try:
        return _acquire(spec, cost)
    except IntegrityError:  # two workers created the row concurrently
        return _acquire(spec, cost)


def peek(spec: BucketSpec) -> float:
    bucket = ApiRateBucket.objects.filter(key=spec.key).first()
    if bucket is None:
        return spec.capacity
    elapsed = max((now() - bucket.updated_at).total_seconds(), 0.0)
    return min(spec.capacity, bucket.tokens + elapsed * spec.refill_per_s)


def _s(key):
    return settings.SYNCQ[key]


def LLM() -> BucketSpec:  # noqa: N802 - named like the plan's bucket constants
    return BucketSpec("llm", _s("LLM_RPM"), _s("LLM_RPM") / 60, _s("LLM_RPD"))


def ITUNES() -> BucketSpec:  # noqa: N802
    return BucketSpec("itunes", _s("ITUNES_RPM"), _s("ITUNES_RPM") / 60)


def YOUTUBE_UNITS() -> BucketSpec:  # noqa: N802
    return BucketSpec("youtube_units", 1000, 1000 / 60, _s("YOUTUBE_DAILY_UNITS"))


def ROOM_REFILL(room_id: int) -> BucketSpec:  # noqa: N802
    return BucketSpec(f"hydrate:room:{room_id}", 1, 1 / 600)
