"""Locking design under real parallelism (§12, NFR-6, ADR-08). Run: pytest -m concurrency."""

import random

import pytest

from apps.catalog.tests.factories import TrackFactory
from apps.core.tests.utils import run_concurrently
from apps.queue_eng.models import QueueItem, QueueVote
from apps.queue_eng.services import voting
from apps.queue_eng.services.enqueue import enqueue
from apps.rooms.models import Room, RoomEvent
from apps.rooms.services.advance import advance, maybe_advance_lazily
from apps.rooms.tests.factories import MembershipFactory, RoomFactory

pytestmark = [pytest.mark.concurrency, pytest.mark.django_db(transaction=True)]


def errors(results):
    """Unexpected failures only: domain outcomes (e.g. STALE_TRACK) are legitimate races."""
    from apps.core.exceptions import DomainError

    return [r for r in results if isinstance(r, Exception) and not isinstance(r, DomainError)]


def assert_playing_invariant(room):
    room.refresh_from_db()
    playing = list(
        QueueItem.objects.filter(room=room, status="PLAYING").values_list("pk", flat=True)
    )
    assert len(playing) <= 1
    assert playing == ([room.current_queue_item_id] if room.current_queue_item_id else [])


def test_30_simultaneous_upvotes():
    room = RoomFactory()
    item = QueueItem.objects.create(room=room, track=TrackFactory())
    users = [MembershipFactory(room=room).user for _ in range(30)]
    results = run_concurrently(lambda i: voting.vote(item.pk, users[i], 1), 30)
    assert not errors(results)
    item.refresh_from_db()
    assert item.vote_score == 30 and QueueVote.objects.filter(queue_item=item).count() == 30


def test_mixed_vote_storm_matches_sum():
    room = RoomFactory()
    item = QueueItem.objects.create(room=room, track=TrackFactory())
    users = [MembershipFactory(room=room).user for _ in range(10)]
    rng = random.Random(7)
    plan = [(users[rng.randrange(10)], rng.choice([-1, 0, 1])) for _ in range(40)]
    results = run_concurrently(lambda i: voting.vote(item.pk, *plan[i]), 40)
    assert not errors(results)
    item.refresh_from_db()
    assert item.vote_score == sum(
        QueueVote.objects.filter(queue_item=item).values_list("vote_value", flat=True)
    )


def test_two_enqueues_at_cap_minus_one():
    room = RoomFactory(max_tracks_per_user=2, autoplay_on_first_add=False)
    user = MembershipFactory(room=room).user
    enqueue(room, user, [TrackFactory().pk], bulk=False)
    candidates = [TrackFactory().pk, TrackFactory().pk]
    results = run_concurrently(lambda i: enqueue(room, user, [candidates[i]], bulk=True), 2)
    assert not errors(results)
    assert sum(len(r.accepted) for r in results) == 1
    assert QueueItem.objects.filter(room=room, added_by=user, status="QUEUED").count() == 2


def test_five_lazy_advances_at_track_end_happen_once():
    room = RoomFactory()
    for _ in range(3):
        QueueItem.objects.create(room=room, track=TrackFactory(duration_ms=1))
    advance(room.pk, None, "COMPLETED")
    first = Room.objects.get(pk=room.pk).current_queue_item_id
    import time

    time.sleep(0.8)
    snapshot = Room.objects.select_related("current_queue_item").get(pk=room.pk)
    results = run_concurrently(lambda _: maybe_advance_lazily(snapshot), 5)
    assert not errors(results)
    assert results.count(True) == 1
    assert QueueItem.objects.get(pk=first).status == "PLAYED"
    assert RoomEvent.objects.filter(room=room, type="TRACK_STARTED").count() == 2
    assert_playing_invariant(room)


def test_interleaved_vote_enqueue_advance_storm():
    room = RoomFactory(max_tracks_per_user=50)
    users = [MembershipFactory(room=room).user for _ in range(5)]
    for _ in range(5):
        QueueItem.objects.create(room=room, track=TrackFactory())
    advance(room.pk, None, "COMPLETED")
    fresh_tracks = [TrackFactory().pk for _ in range(50)]

    def op(i):
        kind = i % 3
        if kind == 0:
            items = list(
                QueueItem.objects.filter(room=room, status__in=["QUEUED", "PLAYING"]).values_list(
                    "pk", "added_by_id"
                )
            )
            pk, owner = items[i % len(items)]
            voter = users[i % 5]
            if owner != voter.pk:
                voting.vote(pk, voter, 1 if i % 2 else -1)
        elif kind == 1:
            enqueue(room, users[i % 5], [fresh_tracks[i]], bulk=False)
        else:
            current = Room.objects.get(pk=room.pk).current_queue_item_id
            advance(room.pk, current, "COMPLETED")
        return True

    results = run_concurrently(op, 50)
    assert not errors(results), errors(results)[:3]
    assert_playing_invariant(room)
    for item in QueueItem.objects.filter(room=room):
        assert item.vote_score == sum(item.votes.values_list("vote_value", flat=True))
