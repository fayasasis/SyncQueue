"""Remaining §11 budgets: vote / skip-vote < 20 ms, recap generation < 50 ms (server CPU).

Wall-clock on Docker Desktop is dominated by ~1 ms per DB round-trip, so like the state bench
these assert mean process CPU time and print wall-clock p95 for reference.
"""

import statistics
import time
from datetime import timedelta

import pytest

from apps.ai_dj.service import build
from apps.catalog.tests.factories import bulk_tracks
from apps.core.timeutils import now
from apps.queue_eng.models import QueueItem, QueueVote
from apps.queue_eng.services import voting
from apps.rooms.models import Room
from apps.rooms.services import skip
from apps.rooms.services.advance import advance
from apps.rooms.tests.factories import MembershipFactory, RoomFactory

pytestmark = [pytest.mark.bench, pytest.mark.django_db(transaction=True)]


def measure(fn, runs):
    wall = []
    started = time.process_time()
    for i in range(runs):
        t = time.perf_counter()
        fn(i)
        wall.append((time.perf_counter() - t) * 1000)
    return (time.process_time() - started) * 1000 / runs, statistics.quantiles(wall, n=20)[18]


def test_vote_and_skip_vote_under_20ms():
    room = RoomFactory(auto_dj_enabled=False, skip_threshold_pct=100)
    voters = [MembershipFactory(room=room).user for _ in range(10)]
    tracks = bulk_tracks(3)
    item = QueueItem.objects.create(room=room, track=tracks[0])
    QueueItem.objects.create(room=room, track=tracks[1])
    advance(room.pk, None, "COMPLETED")
    target = QueueItem.objects.create(room=room, track=tracks[2])

    cpu, p95 = measure(lambda i: voting.vote(target.pk, voters[i % 10], (1, -1, 0)[i % 3]), 60)
    print(f"vote cpu={cpu:.1f}ms wall_p95={p95:.1f}ms")
    assert cpu < 20

    fresh = Room.objects.get(pk=room.pk)
    cpu, p95 = measure(lambda i: skip.cast(fresh, voters[i % 10], item.pk), 30)
    print(f"skip cpu={cpu:.1f}ms wall_p95={p95:.1f}ms")
    assert cpu < 20


def test_recap_generation_under_50ms():
    room = RoomFactory()
    users = [MembershipFactory(room=room).user for _ in range(15)]
    tracks = bulk_tracks(120)
    start = now() - timedelta(hours=6)
    items = [
        QueueItem(
            room=room,
            track=t,
            added_by=users[i % 15],
            status="SKIPPED" if i % 9 == 0 else "PLAYED",
            end_reason="VOTE_SKIP" if i % 9 == 0 else "COMPLETED",
            vote_score=(i % 5) - 1,
            started_at=start + timedelta(minutes=3 * i),
            ended_at=start + timedelta(minutes=3 * i + 3),
            playback_duration_ms=180_000,
        )
        for i, t in enumerate(tracks)
    ]
    QueueItem.objects.bulk_create(items)
    played = list(QueueItem.objects.filter(room=room).values_list("pk", flat=True))
    QueueVote.objects.bulk_create(
        [
            QueueVote(queue_item_id=pk, user=users[(j + 1) % 15], vote_value=1)
            for j, pk in enumerate(played)
        ]
    )
    cpu, p95 = measure(lambda i: build(room, allow_llm=False), 20)
    print(f"recap cpu={cpu:.1f}ms wall_p95={p95:.1f}ms")
    assert cpu < 50
