import pytest

from apps.queue_eng.models import QueueItem
from apps.rooms.models import Room
from apps.rooms.services.advance import advance
from apps.rooms.tests.factories import MembershipFactory

pytestmark = pytest.mark.django_db


def test_pin_requires_moderator_and_has_limit(auth_client, room, listener, co_dj, tracks, queued):
    items = [queued(t, by=listener) for t in tracks(4)]
    res = auth_client(listener).post(f"/api/queue-items/{items[0].pk}/pin/")
    assert res.status_code == 403 and res.data["error"]["code"] == "FORBIDDEN_ROLE"
    client = auth_client(co_dj)
    for item in items[:3]:
        assert client.post(f"/api/queue-items/{item.pk}/pin/").data == {"is_pinned": True}
    res = client.post(f"/api/queue-items/{items[3].pk}/pin/")
    assert res.status_code == 422 and res.data["error"]["code"] == "PIN_LIMIT"
    assert client.delete(f"/api/queue-items/{items[0].pk}/pin/").data == {"is_pinned": False}


def test_owner_removes_own_queued_but_not_others(auth_client, room, listener, tracks, queued):
    mine = queued(tracks(1)[0], by=listener)
    other = queued(tracks(1)[0], by=MembershipFactory(room=room).user)
    client = auth_client(listener)
    assert client.delete(f"/api/queue-items/{mine.pk}/").status_code == 204
    mine.refresh_from_db()
    assert (mine.status, mine.end_reason) == ("REMOVED", "REMOVED")
    res = client.delete(f"/api/queue-items/{other.pk}/")
    assert res.status_code == 403


def test_moderator_removing_playing_item_force_skips(auth_client, room, co_dj, tracks, queued):
    playing = queued(tracks(1)[0])
    nxt = queued(tracks(1)[0])
    advance(room.pk, None, "COMPLETED")
    assert auth_client(co_dj).delete(f"/api/queue-items/{playing.pk}/").status_code == 204
    playing.refresh_from_db()
    assert playing.status == QueueItem.Status.REMOVED
    assert Room.objects.get(pk=room.pk).current_queue_item_id == nxt.pk


def test_owner_cannot_remove_own_playing_item(auth_client, room, listener, tracks, queued):
    playing = queued(tracks(1)[0], by=listener)
    advance(room.pk, None, "COMPLETED")
    assert auth_client(listener).delete(f"/api/queue-items/{playing.pk}/").status_code == 403
