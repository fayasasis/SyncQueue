import pytest

from apps.ai_dj import badges, narrative
from apps.ai_dj.recap import compute_stats
from apps.ai_dj.vectors import base_weight
from apps.catalog.tests.factories import TrackFactory
from apps.queue_eng.models import QueueItem, Reaction
from apps.rooms.models import RoomEvent
from apps.rooms.services.advance import advance
from apps.rooms.tests.factories import MembershipFactory, RoomFactory

pytestmark = pytest.mark.django_db


def playing_room():
    room = RoomFactory(auto_dj_enabled=False)
    guest = MembershipFactory(room=room).user
    for _ in range(2):
        QueueItem.objects.create(room=room, track=TrackFactory(), added_by=room.host)
    advance(room.pk, None, "COMPLETED")
    room.refresh_from_db()
    return room, guest


def react(client, room, item_id, emoji="FIRE"):
    return client.post(
        f"/api/rooms/{room.code}/reactions/",
        {"queue_item_id": item_id, "emoji": emoji},
        format="json",
    )


def test_every_tap_broadcasts_but_counts_once_per_user_and_emoji(auth_client):
    room, guest = playing_room()
    item_id = room.current_queue_item_id
    client = auth_client(guest)
    version = room.state_version

    first = react(client, room, item_id).data
    again = react(client, room, item_id).data
    love = react(client, room, item_id, "LOVE").data
    host = react(auth_client(room.host), room, item_id).data

    assert (first["counted"], again["counted"], love["counted"]) == (True, False, True)
    assert host["counts"] == {"FIRE": 2, "LOVE": 1}
    assert Reaction.objects.count() == 3
    assert RoomEvent.objects.filter(room=room, type="REACTION").count() == 4
    room.refresh_from_db()
    assert room.state_version == version + 4

    state = client.get(f"/api/rooms/{room.code}/state/").data
    assert state["playback"]["reactions"] == {"FIRE": 2, "LOVE": 1}
    burst = [e for e in state["events"] if e["type"] == "REACTION"][-1]
    assert burst["payload"] == {"emoji": "FIRE", "queue_item_id": item_id}


def test_only_the_playing_track_and_known_emoji(auth_client):
    room, guest = playing_room()
    queued = QueueItem.objects.filter(room=room, status="QUEUED").first()
    client = auth_client(guest)

    stale = react(client, room, queued.pk)
    assert stale.status_code == 409 and stale.data["error"]["code"] == "STALE_TRACK"
    bad = react(client, room, room.current_queue_item_id, "POOP")
    assert bad.status_code == 400 and "emoji" in bad.data["error"]["details"]


def test_reactions_raise_auto_dj_weight_but_never_rescue_a_vote_skip():
    plain = QueueItem(end_reason="COMPLETED", vote_score=0, reaction_counts={})
    loved = QueueItem(end_reason="COMPLETED", vote_score=0, reaction_counts={"FIRE": 3})
    flood = QueueItem(end_reason="COMPLETED", vote_score=0, reaction_counts={"FIRE": 40})
    skipped = QueueItem(end_reason="VOTE_SKIP", vote_score=0, reaction_counts={"FIRE": 9})
    assert base_weight(loved) > base_weight(plain)
    assert base_weight(flood) == 1.0 + 2.0  # capped
    assert base_weight(skipped) == -1.5


def test_recap_crowd_favourite_and_spark_badge(auth_client):
    room, guest = playing_room()
    first = room.current_queue_item_id
    for emoji in ("FIRE", "LOVE", "WOW"):
        react(auth_client(guest), room, first, emoji)
    advance(room.pk, first, "COMPLETED")
    room.refresh_from_db()
    react(auth_client(room.host), room, room.current_queue_item_id)
    advance(room.pk, room.current_queue_item_id, "COMPLETED")

    stats = compute_stats(room)
    assert stats["crowd_favourite"]["queue_item_id"] == first
    assert stats["crowd_favourite"]["total"] == 3
    assert stats["total_reactions"] == 4
    assert stats["users"][guest.pk]["reactions_sent"] == 3
    awarded = {b["user_id"]: b["badge"] for b in badges.assign(stats["users"])}
    assert awarded[guest.pk] == "SPARK"
    assert "crowd's favourite was" in narrative.template_text(stats, {})


def test_no_reactions_means_no_crowd_favourite():
    room, _ = playing_room()
    advance(room.pk, room.current_queue_item_id, "COMPLETED")
    assert compute_stats(room)["crowd_favourite"] is None
