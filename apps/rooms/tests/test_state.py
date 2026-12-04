from datetime import timedelta

import pytest
from freezegun import freeze_time

from apps.catalog.tests.factories import TrackFactory
from apps.core.timeutils import now
from apps.queue_eng.models import QueueItem
from apps.rooms.models import Room
from apps.rooms.services.advance import advance
from apps.rooms.tests.factories import MembershipFactory, RoomFactory

pytestmark = pytest.mark.django_db


@pytest.fixture
def setup(auth_client):
    room = RoomFactory()
    member = MembershipFactory(room=room)
    for i in range(3):
        QueueItem.objects.create(
            room=room, track=TrackFactory(duration_ms=10_000), added_by=member.user if i else None
        )
    advance(room.pk, None, "COMPLETED")
    return room, member, auth_client(member.user)


def get_state(client, room, v=None, e=None):
    params = "&".join(f"{k}={val}" for k, val in (("v", v), ("e", e)) if val is not None)
    return client.get(f"/api/rooms/{room.code.lower()}/state/?{params}")


def test_full_snapshot_shape(setup):
    room, member, client = setup
    res = get_state(client, room)
    data = res.data
    assert res["Cache-Control"] == "no-store"
    assert data["changed"] is True and data["version"] == Room.objects.get(pk=room.pk).state_version
    assert data["room"]["display_code"] == room.display_code
    assert data["me"]["role"] == "LISTENER" and data["me"]["can"] == {
        "playback": False,
        "moderate": False,
    }
    pb = data["playback"]
    assert pb["state"] == "PLAYING" and pb["source"] == "AUDIUS_STREAM"
    assert pb["url"].startswith("https://api.audius.co/") and pb["duration_ms"] == 10_000
    assert pb["track"]["artwork_url"] == ""
    assert [q["rank"] for q in data["queue"]] == [1, 2]
    assert data["me"]["my_active_count"] == 2
    assert data["skip"]["needed"] >= 1 and isinstance(data["server_now_ms"], int)
    assert data["last_event_id"] == data["events"][-1]["id"]


def test_unchanged_delta_is_small(setup):
    room, _, client = setup
    first = get_state(client, room).data
    again = get_state(client, room, v=first["version"], e=first["last_event_id"]).data
    assert again["changed"] is False and again["events"] == []
    assert set(again) == {
        "changed",
        "version",
        "server_now_ms",
        "skip",
        "active_listeners",
        "events",
        "last_event_id",
    }


def test_query_budgets(setup, django_assert_max_num_queries):
    room, _, client = setup
    first = get_state(client, room).data
    with django_assert_max_num_queries(4):  # room+membership, skip/active, + session/user
        get_state(client, room, v=first["version"], e=first["last_event_id"])
    with django_assert_max_num_queries(13):
        get_state(client, room, v=0, e=first["last_event_id"])


def test_track_end_advances_without_client_action(setup):
    room, _, client = setup
    first_item = Room.objects.get(pk=room.pk).current_queue_item_id
    with freeze_time(now() + timedelta(seconds=11)):
        data = get_state(client, room).data
    assert data["playback"]["queue_item_id"] != first_item
    assert any(e["type"] == "TRACK_STARTED" for e in data["events"])
    assert QueueItem.objects.get(pk=first_item).status == "PLAYED"


def test_non_member_and_404(auth_client, setup):
    room, _, _ = setup
    outsider = auth_client(MembershipFactory().user)
    assert get_state(outsider, room).data["error"]["code"] == "NOT_A_MEMBER"
    assert outsider.get("/api/rooms/ZZZ999/state/").status_code == 404


def test_heartbeat_marks_member_active(setup):
    room, member, client = setup
    with freeze_time(now() + timedelta(minutes=5)):
        before = get_state(client, room).data["active_listeners"]
    assert before >= 1


def test_unchanged_poll_still_sees_events_from_a_newer_version(setup, auth_client):
    room, member, client = setup
    first = get_state(client, room).data
    from apps.accounts.tests.factories import UserFactory
    from apps.rooms.services.membership import join

    join(room, UserFactory())
    data = get_state(client, room, v=first["version"], e=first["last_event_id"]).data
    assert data["changed"] is True and [e["type"] for e in data["events"]] == ["JOINED"]
