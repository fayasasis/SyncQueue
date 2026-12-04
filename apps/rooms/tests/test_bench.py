"""State endpoint budgets (§11): unchanged < 5 ms, changed < 15 ms server time.

Production runs MySQL ~0.1 ms away; dev machines (Docker Desktop) add ~1 ms of network per
round-trip and large run-to-run jitter. So this bench asserts host-independent properties:
the number of DB round-trips per path and the mean server CPU time per request (process time,
which excludes waiting on the network). DB execution itself is checked via EXPLAIN in the
ranking/index tests. Wall-clock p50/p95 are printed for reference.
"""

import statistics
import time

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from apps.catalog.tests.factories import TrackFactory
from apps.queue_eng.models import QueueItem
from apps.rooms.services import snapshot
from apps.rooms.services.advance import advance
from apps.rooms.tests.factories import MembershipFactory, RoomFactory

pytestmark = [pytest.mark.bench, pytest.mark.django_db(transaction=True)]
RUNS = 150


def round_trips(fn) -> int:
    with CaptureQueriesContext(connection) as ctx:
        fn()
    return len(ctx.captured_queries)


def measure(fn) -> tuple[float, float, float]:
    wall = []
    cpu_started = time.process_time()
    for _ in range(RUNS):
        started = time.perf_counter()
        fn()
        wall.append((time.perf_counter() - started) * 1000)
    cpu_ms = (time.process_time() - cpu_started) * 1000 / RUNS
    return cpu_ms, statistics.median(wall), statistics.quantiles(wall, n=20)[18]


def test_state_budgets():
    room = RoomFactory()
    members = [MembershipFactory(room=room) for _ in range(8)]
    for m in members:
        for _ in range(3):
            QueueItem.objects.create(
                room=room, track=TrackFactory(duration_ms=600_000), added_by=m.user
            )
    advance(room.pk, None, "COMPLETED")
    user = members[0].user
    first = snapshot.state(room.code, user, None, None)

    def unchanged():
        snapshot.state(room.code, user, first["version"], first["last_event_id"])

    def changed():
        snapshot.state(room.code, user, 0, first["last_event_id"])

    for fn, budget, max_trips in ((unchanged, 5, 2), (changed, 15, 8)):
        trips = round_trips(fn)
        cpu, p50, p95 = measure(fn)
        print(f"{fn.__name__}: trips={trips} cpu={cpu:.1f}ms wall p50={p50:.1f} p95={p95:.1f}ms")
        assert trips <= max_trips
        assert cpu < budget, f"{fn.__name__}: {cpu:.1f}ms CPU >= {budget}ms"
