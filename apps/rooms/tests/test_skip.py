from datetime import timedelta

import pytest
from freezegun import freeze_time

from apps.catalog.tests.factories import TrackFactory
from apps.core.tests.utils import run_concurrently
from apps.core.timeutils import now
from apps.queue_eng.models import QueueItem, SkipVote
from apps.rooms.models import Room, RoomEvent, RoomMembership
from apps.rooms.services.advance import advance
from apps.rooms.services.skip import needed
from apps.rooms.tests.factories import MembershipFactory, RoomFactory


@pytest.mark.parametrize(
    "active,pct,expected", [(1, 60, 1), (4, 60, 3), (6, 60, 4), (5, 50, 3), (3, 100, 3), (0, 60, 1)]
)
def test_quorum_math(active, pct, expected):
    assert needed(active, pct) == expected


def playing_room(listeners=3, pct=60):
    room = RoomFactory(skip_threshold_pct=pct, auto_dj_enabled=False)
    users = [MembershipFactory(room=room).user for _ in range(listeners)]
    for _ in range(2):
        QueueItem.objects.create(room=room, track=TrackFactory())
    advance(room.pk, None, "COMPLETED")
    room.refresh_from_db()
    return room, users


def vote(client, room, item_id, method="post"):
    return getattr(client, method)(
        f"/api/rooms/{room.code}/skip-vote/", {"queue_item_id": item_id}, format="json"
    )


@pytest.mark.django_db
def test_votes_reach_quorum_and_advance_once(auth_client):
    room, users = playing_room(listeners=3)  # 4 active incl. host → needs 3
    current = room.current_queue_item_id
    r1 = vote(auth_client(users[0]), room, current).data
    assert (r1["votes"], r1["needed"], r1["active_listeners"], r1["advanced"]) == (1, 3, 4, False)
    again = vote(auth_client(users[0]), room, current).data
    assert again["votes"] == 1  # duplicate is idempotent
    vote(auth_client(users[1]), room, current)
    r3 = vote(auth_client(users[2]), room, current).data
    assert r3["advanced"] is True
    assert QueueItem.objects.get(pk=current).end_reason == "VOTE_SKIP"
    stale = vote(auth_client(users[0]), room, current)
    assert stale.status_code == 409 and stale.data["error"]["code"] == "STALE_TRACK"


@pytest.mark.django_db
def test_retract_removes_vote(auth_client):
    room, users = playing_room()
    current = room.current_queue_item_id
    client = auth_client(users[0])
    vote(client, room, current)
    res = vote(client, room, current, method="delete").data
    assert res["votes"] == 0 and res["i_voted"] is False
    assert not SkipVote.objects.exists()


@pytest.mark.django_db
def test_listener_leaving_triggers_lazy_skip_on_next_poll(auth_client):
    room, users = playing_room(listeners=3, pct=50)  # 4 active → needs 2
    current = room.current_queue_item_id
    vote(auth_client(users[0]), room, current)
    with freeze_time(now() + timedelta(seconds=31)):
        # only the voter keeps polling; everyone else drops out of the active window
        RoomMembership.objects.filter(room=room, user=users[0]).update(last_seen_at=now())
        data = auth_client(users[0]).get(f"/api/rooms/{room.code}/state/").data
    assert data["playback"]["queue_item_id"] != current
    assert QueueItem.objects.get(pk=current).end_reason == "VOTE_SKIP"


@pytest.mark.concurrency
@pytest.mark.django_db(transaction=True)
def test_six_simultaneous_votes_transition_exactly_once():
    room, users = playing_room(listeners=5, pct=60)  # 6 active → needs 4
    voters = [room.host, *users]
    current = room.current_queue_item_id
    from apps.rooms.services import skip

    results = run_concurrently(
        lambda i: skip.cast(Room.objects.get(pk=room.pk), voters[i], current), 6
    )
    from apps.core.exceptions import DomainError

    unexpected = [r for r in results if isinstance(r, Exception) and not isinstance(r, DomainError)]
    assert not unexpected
    assert QueueItem.objects.filter(room=room, status="SKIPPED").count() == 1
    assert RoomEvent.objects.filter(room=room, type="SKIPPED").count() == 1
    assert RoomEvent.objects.filter(room=room, type="TRACK_STARTED").count() == 2
