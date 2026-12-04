from datetime import timedelta

import pytest
from freezegun import freeze_time

from apps.catalog.tests.factories import TrackFactory
from apps.core.timeutils import ms_between, now
from apps.queue_eng.models import QueueItem
from apps.rooms.models import Room
from apps.rooms.tests.factories import MembershipFactory, RoomFactory

pytestmark = pytest.mark.django_db


@pytest.fixture
def playing_room():
    room = RoomFactory()
    for _ in range(2):
        QueueItem.objects.create(room=room, track=TrackFactory(duration_ms=200_000))
    return room


def control(client, room, **body):
    return client.post(f"/api/rooms/{room.code}/playback/", body, format="json")


def position(room):
    room.refresh_from_db()
    if room.state == Room.State.PAUSED:
        return room.paused_offset_ms
    return ms_between(room.track_started_at, now())


def test_play_pause_resume_keeps_position(auth_client, playing_room):
    host = auth_client(playing_room.host)
    with freeze_time(now()) as frozen:
        assert control(host, playing_room, action="play").data["playback"]["state"] == "PLAYING"
        frozen.tick(timedelta(milliseconds=42_300))
        paused = control(host, playing_room, action="pause").data["playback"]
        assert paused["state"] == "PAUSED" and paused["paused_offset_ms"] == 42_300
        frozen.tick(timedelta(seconds=30))
        assert position(playing_room) == 42_300
        control(host, playing_room, action="play")
        frozen.tick(timedelta(milliseconds=700))
        assert position(playing_room) == 43_000


def test_seek_while_paused_and_clamped(auth_client, playing_room):
    host = auth_client(playing_room.host)
    control(host, playing_room, action="play")
    control(host, playing_room, action="pause")
    control(host, playing_room, action="seek", position_ms=90_000)
    assert position(playing_room) == 90_000
    control(host, playing_room, action="seek", position_ms=10_000_000)
    assert position(playing_room) == 199_000


def test_skip_requires_current_item(auth_client, playing_room):
    host = auth_client(playing_room.host)
    control(host, playing_room, action="play")
    current = Room.objects.get(pk=playing_room.pk).current_queue_item_id
    stale = control(host, playing_room, action="skip", queue_item_id=current + 999)
    assert stale.status_code == 409 and stale.data["error"]["code"] == "STALE_TRACK"
    ok = control(host, playing_room, action="skip", queue_item_id=current)
    assert ok.status_code == 200 and ok.data["playback"]["queue_item_id"] != current
    assert QueueItem.objects.get(pk=current).end_reason == "HOST_SKIP"


def test_only_host_controls_playback(auth_client, playing_room):
    co_dj = MembershipFactory(room=playing_room, role="CO_DJ").user
    res = control(auth_client(co_dj), playing_room, action="play")
    assert res.status_code == 403 and res.data["error"]["code"] == "FORBIDDEN_ROLE"


def test_seek_requires_position(auth_client, playing_room):
    host = auth_client(playing_room.host)
    control(host, playing_room, action="play")
    assert control(host, playing_room, action="seek").status_code == 400
