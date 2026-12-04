"""Query plans at realistic volume (§11): the hot paths must use their indexes."""

import pytest
from django.db import connection
from django.db.models import Q

from apps.catalog.models import Track
from apps.catalog.tests.factories import bulk_tracks
from apps.queue_eng.models import QueueItem
from apps.queue_eng.services.ranking import ranked_queue
from apps.rooms.models import RoomMembership
from apps.rooms.services.membership import active_cutoff
from apps.rooms.tests.factories import MembershipFactory, RoomFactory

pytestmark = [pytest.mark.bench, pytest.mark.django_db(transaction=True)]


def plan(sql, params) -> list[dict]:
    with connection.cursor() as cursor:
        cursor.execute("EXPLAIN " + sql, params)
        names = [c[0] for c in cursor.description]
        return [dict(zip(names, row, strict=True)) for row in cursor.fetchall()]


def row_for(rows, table):
    return next(r for r in rows if r["table"] == table)


@pytest.fixture
def volume():
    tracks = bulk_tracks(5000)
    rooms = [RoomFactory() for _ in range(50)]
    for room in rooms[:5]:
        for _ in range(10):
            MembershipFactory(room=room)
    QueueItem.objects.bulk_create(
        [
            QueueItem(room=room, track=tracks[(r * 60 + i) % len(tracks)], vote_score=i % 7)
            for r, room in enumerate(rooms)
            for i in range(60)
        ]
    )
    with connection.cursor() as cursor:
        for table in ("catalog_track", "queue_eng_queueitem", "rooms_roommembership", "rooms_room"):
            cursor.execute(f"ANALYZE TABLE {table}")
            cursor.fetchall()
    return rooms


def test_hot_query_plans_use_indexes(volume):
    room = volume[0]
    ranked = plan(*ranked_queue(room.pk).query.sql_with_params())
    assert row_for(ranked, "queue_eng_queueitem")["key"] == "idx_queue_rank"

    active = plan(
        *RoomMembership.objects.filter(
            room_id=room.pk, left_at__isnull=True, last_seen_at__gte=active_cutoff()
        )
        .values("pk")
        .query.sql_with_params()
    )
    assert row_for(active, "rooms_roommembership")["type"] in ("ref", "range")

    prefix = plan("SELECT id FROM catalog_track WHERE search_key LIKE %s LIMIT 5", ["mal%"])
    assert prefix[0]["type"] == "range" and "search_key" in prefix[0]["key"]

    fulltext = plan(
        "SELECT id FROM catalog_track WHERE MATCH(title, artist, album, mood_tags) "
        "AGAINST (%s IN BOOLEAN MODE) LIMIT 5",
        ["+malare*"],
    )
    assert fulltext[0]["type"] == "fulltext"

    by_language = plan(
        *Track.objects.filter(Q(language="tamil"), energy_score__range=(0.3, 0.6))
        .values_list("pk")
        .query.sql_with_params()
    )
    assert by_language[0]["key"] == "idx_track_lang_energy"
