import pytest

from apps.queue_eng.models import QueueVote
from apps.rooms.models import Room
from apps.rooms.tests.factories import MembershipFactory

pytestmark = pytest.mark.django_db


def vote(client, item, value):
    return client.post(f"/api/queue-items/{item.pk}/vote/", {"value": value}, format="json")


def test_set_semantics_up_down_clear(auth_client, room, listener, co_dj, tracks, queued):
    item = queued(tracks(1)[0], by=co_dj)
    client = auth_client(listener)
    v0 = Room.objects.get(pk=room.pk).state_version
    assert vote(client, item, 1).data == {"vote_score": 1, "my_vote": 1}
    assert vote(client, item, 1).data == {"vote_score": 1, "my_vote": 1}
    assert Room.objects.get(pk=room.pk).state_version == v0 + 1
    assert vote(client, item, -1).data == {"vote_score": -1, "my_vote": -1}
    assert vote(client, item, 0).data == {"vote_score": 0, "my_vote": 0}
    assert QueueVote.objects.count() == 0


def test_self_vote_and_bad_value_and_non_member(auth_client, room, listener, tracks, queued):
    item = queued(tracks(1)[0], by=listener)
    res = vote(auth_client(listener), item, 1)
    assert res.status_code == 422 and res.data["error"]["code"] == "SELF_VOTE"
    assert vote(auth_client(room.host), item, 2).status_code == 400
    outsider = MembershipFactory().user
    assert vote(auth_client(outsider), item, 1).data["error"]["code"] == "NOT_A_MEMBER"


def test_vote_on_finished_item_is_stale(auth_client, room, listener, tracks, queued):
    item = queued(tracks(1)[0], status="PLAYED")
    res = vote(auth_client(listener), item, 1)
    assert res.status_code == 409 and res.data["error"]["code"] == "STALE_TRACK"


def test_ai_picks_can_be_voted(auth_client, room, listener, tracks, queued):
    item = queued(tracks(1)[0], is_ai_pick=True)
    assert vote(auth_client(listener), item, 1).data["vote_score"] == 1
