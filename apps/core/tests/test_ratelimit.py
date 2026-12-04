from datetime import timedelta

import pytest
from freezegun import freeze_time

from apps.core.models import ApiRateBucket
from apps.core.ratelimit import BucketSpec, peek, try_acquire
from apps.core.tests.utils import run_concurrently
from apps.core.timeutils import now


@pytest.mark.django_db
def test_refill_math_and_capacity_cap():
    spec = BucketSpec("t", capacity=2, refill_per_s=1)
    with freeze_time(now()) as frozen:
        assert try_acquire(spec) and try_acquire(spec)
        assert not try_acquire(spec)
        frozen.tick(timedelta(milliseconds=500))
        assert not try_acquire(spec)
        frozen.tick(timedelta(milliseconds=600))
        assert try_acquire(spec)
        frozen.tick(timedelta(hours=1))
        assert peek(spec) == 2


@pytest.mark.django_db
def test_daily_limit_and_rollover():
    spec = BucketSpec("d", capacity=10, refill_per_s=10, day_limit=2)
    with freeze_time("2026-12-04 23:59:00") as frozen:
        assert try_acquire(spec) and try_acquire(spec)
        assert not try_acquire(spec)
        frozen.tick(timedelta(minutes=2))
        assert try_acquire(spec)
        assert ApiRateBucket.objects.get(key="d").day_count == 1


@pytest.mark.django_db
def test_cost_greater_than_one():
    spec = BucketSpec("c", capacity=150, refill_per_s=0, day_limit=None)
    assert try_acquire(spec, cost=100)
    assert not try_acquire(spec, cost=100)


@pytest.mark.django_db(transaction=True)
def test_concurrent_acquire_never_oversells():
    spec = BucketSpec("race", capacity=5, refill_per_s=0)
    results = run_concurrently(lambda _: try_acquire(spec), 20)
    assert not [r for r in results if isinstance(r, Exception)]
    assert results.count(True) == 5
