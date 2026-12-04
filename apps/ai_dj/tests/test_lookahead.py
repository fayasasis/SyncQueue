import pytest

from apps.ai_dj import lookahead
from apps.catalog.tests.factories import TrackFactory
from apps.core.tests.utils import run_concurrently
from apps.queue_eng.models import QueueItem
from apps.queue_eng.services.enqueue import enqueue
from apps.queue_eng.services.ranking import ranked_queue
from apps.rooms.models import Room
from apps.rooms.services.advance import advance
from apps.rooms.tests.factories import MembershipFactory, RoomFactory


@pytest.fixture(autouse=True)
def no_threads(monkeypatch):
    spawned = []
    monkeypatch.setattr(lookahead, "spawn", lambda fn, *args: spawned.append((fn, args)))
    return spawned


def catalog(n=10):
    return [TrackFactory(genre="lofi", language="malayalam") for _ in range(n)]


@pytest.mark.django_db
def test_queue_draining_while_playing_gets_exactly_one_ai_pick():
    catalog()
    room = RoomFactory()
    user = MembershipFactory(room=room).user
    enqueue(room, user, [TrackFactory().pk], bulk=False)  # autoplay → PLAYING, hook fires
    picks = QueueItem.objects.filter(room=room, is_ai_pick=True, status="QUEUED")
    assert picks.count() == 1
    lookahead.autodj_hook(room.pk)
    assert picks.count() == 1

    enqueue(room, user, [TrackFactory().pk], bulk=False)
    assert ranked_queue(room.pk).first().is_ai_pick is False


@pytest.mark.django_db
def test_disabled_autodj_goes_idle():
    catalog()
    room = RoomFactory(auto_dj_enabled=False)
    item = QueueItem.objects.create(room=room, track=TrackFactory())
    advance(room.pk, None, "COMPLETED")
    advance(room.pk, item.pk, "COMPLETED")
    assert Room.objects.get(pk=room.pk).state == Room.State.IDLE
    assert not QueueItem.objects.filter(room=room, is_ai_pick=True).exists()


@pytest.mark.django_db
def test_idle_safety_net_restarts_room_with_history():
    catalog()
    room = RoomFactory(auto_dj_enabled=False)
    item = QueueItem.objects.create(room=room, track=TrackFactory())
    advance(room.pk, None, "COMPLETED")
    advance(room.pk, item.pk, "COMPLETED")
    Room.objects.filter(pk=room.pk).update(auto_dj_enabled=True)
    lookahead.autodj_hook(room.pk)
    room.refresh_from_db()
    assert room.state == Room.State.PLAYING and room.current_queue_item.is_ai_pick
    assert QueueItem.objects.filter(room=room, is_ai_pick=True, status="QUEUED").count() == 1


@pytest.mark.django_db
def test_fresh_room_is_never_auto_started():
    catalog()
    room = RoomFactory()
    assert lookahead.autodj_hook(room.pk) is None
    assert Room.objects.get(pk=room.pk).state == Room.State.IDLE


@pytest.mark.django_db
def test_empty_catalog_schedules_refill(no_threads):
    room = RoomFactory()
    QueueItem.objects.create(room=room, track=TrackFactory())
    advance(room.pk, None, "COMPLETED")  # the only track is now playing; nothing else exists
    assert no_threads and no_threads[0][0] is lookahead._refill
    assert lookahead.refill_queries(lookahead.vectors.CHILL_PRIOR)[0] == "chill lofi"


@pytest.mark.concurrency
@pytest.mark.django_db(transaction=True)
def test_concurrent_hooks_insert_one_pick():
    catalog()
    room = RoomFactory()
    QueueItem.objects.create(room=room, track=TrackFactory())
    from apps.rooms.services.advance import _advance

    _advance(room.pk, None, "COMPLETED")  # PLAYING with an empty queue, no hook yet
    results = run_concurrently(lambda _: lookahead.autodj_hook(room.pk), 5)
    assert not [r for r in results if isinstance(r, Exception)]
    assert QueueItem.objects.filter(room=room, is_ai_pick=True, status="QUEUED").count() == 1
