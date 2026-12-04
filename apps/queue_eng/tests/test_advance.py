from datetime import timedelta

import pytest
from django.db import connection
from freezegun import freeze_time

from apps.core.timeutils import now
from apps.queue_eng.models import QueueItem
from apps.queue_eng.services.ranking import ranked_queue
from apps.rooms.models import Room, RoomEvent
from apps.rooms.services.advance import advance, maybe_advance_lazily

pytestmark = pytest.mark.django_db


def test_rank_order_pinned_user_ai_votes_fifo(room, tracks, queued, listener):
    t = tracks(6)
    ai = queued(t[0], is_ai_pick=True, vote_score=10)
    low = queued(t[1], by=listener)
    high = queued(t[2], by=listener, vote_score=3)
    pinned = queued(t[3], by=listener, is_pinned=True, vote_score=-5)
    low2 = queued(t[4], by=listener)
    queued(t[5], status=QueueItem.Status.PLAYED)
    assert [i.pk for i in ranked_queue(room.pk)] == [pinned.pk, high.pk, low.pk, low2.pk, ai.pk]


def test_rank_query_uses_composite_index(room):
    sql, params = ranked_queue(room.pk).query.sql_with_params()
    with connection.cursor() as cursor:
        cursor.execute("EXPLAIN " + sql, params)
        cols = [c[0] for c in cursor.description]
        plans = [dict(zip(cols, row, strict=True)) for row in cursor.fetchall()]
    queue_plan = next(p for p in plans if p["table"] == "queue_eng_queueitem")
    assert "idx_queue_rank" in (queue_plan["possible_keys"] or "")


def test_advance_promotes_and_snapshots(room, tracks, queued, listener):
    first, second = (queued(t, by=listener) for t in tracks(2, duration_ms=200_000))
    assert advance(room.pk, None, "COMPLETED")
    room.refresh_from_db()
    first.refresh_from_db()
    assert room.state == Room.State.PLAYING and room.current_queue_item_id == first.pk
    assert (first.status, first.playback_source, first.playback_duration_ms) == (
        "PLAYING",
        "AUDIUS_STREAM",
        200_000,
    )
    assert room.track_started_at == first.started_at

    assert advance(room.pk, first.pk, "COMPLETED")
    first.refresh_from_db()
    room.refresh_from_db()
    assert first.status == "PLAYED" and first.end_reason == "COMPLETED"
    assert room.current_queue_item_id == second.pk


def test_stale_cas_is_a_noop(room, tracks, queued):
    item = queued(tracks(1)[0])
    advance(room.pk, None, "COMPLETED")
    version = Room.objects.get(pk=room.pk).state_version
    assert advance(room.pk, None, "COMPLETED") is False
    assert advance(room.pk, item.pk + 999, "COMPLETED") is False
    assert Room.objects.get(pk=room.pk).state_version == version


def test_empty_queue_goes_idle_and_skip_emits_event(room, tracks, queued):
    item = queued(tracks(1)[0])
    advance(room.pk, None, "COMPLETED")
    advance(room.pk, item.pk, "HOST_SKIP")
    room.refresh_from_db()
    item.refresh_from_db()
    assert room.state == Room.State.IDLE and room.current_queue_item_id is None
    assert item.status == "SKIPPED"
    assert RoomEvent.objects.filter(room=room, type="SKIPPED").count() == 1


def test_unplayable_items_are_skipped_over(room, tracks, queued):
    bad = queued(
        tracks(1, source="ITUNES", stream_url=None, preview_url="https://a.itunes.apple.com/p")[0]
    )
    good = queued(tracks(1)[0])
    advance(room.pk, None, "COMPLETED")
    bad.refresh_from_db()
    assert bad.status == "REMOVED"
    assert Room.objects.get(pk=room.pk).current_queue_item_id == good.pk


def test_lazy_advance_after_end_plus_grace(room, tracks, queued):
    queued(tracks(1, duration_ms=10_000)[0])
    queued(tracks(1)[0])
    with freeze_time(now()) as frozen:
        advance(room.pk, None, "COMPLETED")
        loaded = Room.objects.select_related("current_queue_item").get(pk=room.pk)
        frozen.tick(timedelta(milliseconds=10_700))
        assert maybe_advance_lazily(loaded) is False
        frozen.tick(timedelta(milliseconds=100))
        assert maybe_advance_lazily(loaded) is True
    assert RoomEvent.objects.filter(room=room, type="TRACK_STARTED").count() == 2
