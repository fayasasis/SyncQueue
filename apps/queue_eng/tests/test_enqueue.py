import pytest
from django.db import transaction

from apps.catalog.search import cache
from apps.queue_eng.models import QueueItem, RoomSharedCrate
from apps.rooms.models import Room, RoomEvent
from apps.rooms.tests.factories import MembershipFactory

pytestmark = pytest.mark.django_db


def post(client, room, body):
    return client.post(f"/api/rooms/{room.code}/queue/", body, format="json")


def make_cache(track_list):
    return cache.put(
        "k",
        parsed_json={},
        display_title="Mix",
        intent="ENTITY",
        layer="L2",
        track_ids=[t.pk for t in track_list],
        sample_query="mix",
    )


def test_single_add_autoplays_idle_room(auth_client, room, listener, tracks):
    t = tracks(1)[0]
    res = post(auth_client(listener), room, {"track_id": t.pk})
    assert res.status_code == 201 and res.data["accepted"][0]["track"]["id"] == t.pk
    room.refresh_from_db()
    assert room.state == Room.State.PLAYING
    assert RoomEvent.objects.filter(room=room, type="QUEUED").exists()


def test_autoplay_can_be_disabled(auth_client, room, listener, tracks):
    Room.objects.filter(pk=room.pk).update(autoplay_on_first_add=False)
    post(auth_client(listener), room, {"track_id": tracks(1)[0].pk})
    assert Room.objects.get(pk=room.pk).state == Room.State.IDLE


def test_listener_bulk_is_capped_with_reasons(auth_client, room, listener, tracks):
    ts = tracks(25)
    sc = make_cache(ts)
    res = post(auth_client(listener), room, {"search_cache_id": sc.pk})
    assert res.status_code == 200
    assert len(res.data["accepted"]) == 5
    assert {r["reason"] for r in res.data["rejected"]} == {"CAP_REACHED"}
    assert len(res.data["rejected"]) == 20
    assert RoomEvent.objects.filter(room=room, type="BULK_QUEUED").count() == 1


def test_playing_item_does_not_count_toward_cap(auth_client, room, listener, tracks):
    Room.objects.filter(pk=room.pk).update(auto_dj_enabled=False)  # keep the catalog unpicked
    client = auth_client(listener)
    ts = tracks(6)
    for t in ts:
        res = post(client, room, {"track_id": t.pk})
    assert res.status_code == 201  # 1 playing + 5 queued


def test_single_add_over_cap_is_422(auth_client, room, listener, tracks):
    Room.objects.filter(pk=room.pk).update(max_tracks_per_user=1, autoplay_on_first_add=False)
    client = auth_client(listener)
    a, b = tracks(2)
    post(client, room, {"track_id": a.pk})
    res = post(client, room, {"track_id": b.pk})
    assert res.status_code == 422
    assert res.data["error"] == {
        "code": "QUEUE_CAP_REACHED",
        "message": "You already have 1 tracks queued.",
        "details": {"cap": 1},
    }


def test_co_dj_bulk_is_cap_exempt(auth_client, room, co_dj, tracks):
    sc = make_cache(tracks(12))
    res = post(auth_client(co_dj), room, {"search_cache_id": sc.pk})
    assert len(res.data["accepted"]) == 12


def test_duplicates_and_unplayable(auth_client, room, listener, tracks):
    client = auth_client(listener)
    t = tracks(1)[0]
    post(client, room, {"track_id": t.pk})
    dup = post(client, room, {"track_id": t.pk})
    assert dup.status_code == 409 and dup.data["error"]["code"] == "DUPLICATE_IN_QUEUE"

    itunes = tracks(
        1, source="ITUNES", stream_url=None, preview_url="https://a.itunes.apple.com/p"
    )[0]
    res = post(client, room, {"track_id": itunes.pk})
    assert res.status_code == 422 and res.data["error"]["code"] == "NOT_PLAYABLE"


def test_crate_source_and_subset(auth_client, room, listener, tracks):
    ts = tracks(4)
    sc = make_cache(ts)
    crate = RoomSharedCrate.objects.create(
        room=room, search_cache=sc, title="Mix", last_shared_at=sc.created_at
    )
    res = post(
        auth_client(listener), room, {"crate_id": crate.pk, "track_ids": [ts[2].pk, ts[0].pk]}
    )
    assert [a["track"]["id"] for a in res.data["accepted"]] == [ts[0].pk, ts[2].pk]


def test_ai_pick_stays_below_new_user_tracks(auth_client, room, listener, tracks, queued):
    Room.objects.filter(pk=room.pk).update(autoplay_on_first_add=False)
    ai = queued(tracks(1)[0], is_ai_pick=True)
    post(auth_client(listener), room, {"track_id": tracks(1)[0].pk})
    ranked = list(QueueItem.objects.filter(room=room, status="QUEUED").order_by("is_ai_pick"))
    assert ranked[-1].pk == ai.pk


def test_ended_room_and_non_member(auth_client, room, listener, tracks):
    outsider = MembershipFactory().user
    res = post(auth_client(outsider), room, {"track_id": tracks(1)[0].pk})
    assert res.status_code == 403 and res.data["error"]["code"] == "NOT_A_MEMBER"
    Room.objects.filter(pk=room.pk).update(state=Room.State.ENDED)
    res = post(auth_client(listener), room, {"track_id": tracks(1)[0].pk})
    assert res.status_code == 409 and res.data["error"]["code"] == "ROOM_ENDED"


def test_body_must_name_exactly_one_source(auth_client, room, listener):
    res = post(auth_client(listener), room, {"track_id": 1, "search_cache_id": 2})
    assert res.status_code == 400


def test_enqueue_inside_outer_transaction_still_autoplays(room, listener, tracks):
    from apps.queue_eng.services.enqueue import enqueue

    with transaction.atomic():
        enqueue(room, listener, [tracks(1)[0].pk], bulk=False)
    assert Room.objects.get(pk=room.pk).state == Room.State.PLAYING
