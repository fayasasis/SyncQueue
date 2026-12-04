"""Python half of the queue-ranking parity check (the JS half is tests_js/ranking.test.mjs)."""

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from apps.catalog.tests.factories import TrackFactory
from apps.queue_eng.models import QueueItem
from apps.queue_eng.services.ranking import ranked_queue
from apps.rooms.tests.factories import RoomFactory

FIXTURE = Path(__file__).resolve().parents[1] / "tests_js" / "fixtures" / "ranking.json"


@pytest.mark.django_db
def test_python_rank_order_matches_shared_fixture():
    data = json.loads(FIXTURE.read_text())
    room = RoomFactory()
    by_fixture_id = {}
    # Insert in fixture-id order so created_at ties (ids 3 and 6) fall back to id order,
    # exactly like the trailing "id" key in RANK_ORDER and the JS comparator.
    for item in sorted(data["items"], key=lambda i: i["id"]):
        qi = QueueItem.objects.create(
            room=room,
            track=TrackFactory(),
            is_pinned=item["is_pinned"],
            is_ai_pick=item["is_ai_pick"],
            vote_score=item["vote_score"],
        )
        QueueItem.objects.filter(pk=qi.pk).update(
            created_at=datetime.fromtimestamp(item["created_at_ms"] / 1000, tz=UTC)
        )
        by_fixture_id[qi.pk] = item["id"]
    order = [by_fixture_id[qi.pk] for qi in ranked_queue(room.pk)]
    assert order == data["expected_order"]
