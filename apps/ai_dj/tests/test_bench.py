"""Auto-DJ pick budget (NFR-7): < 15 ms for 2 000 candidates (server CPU; see rooms bench)."""

import time

import pytest

from apps.ai_dj.recommender import recommend
from apps.catalog.tests.factories import bulk_tracks
from apps.rooms.models import Room
from apps.rooms.tests.factories import RoomFactory

pytestmark = [pytest.mark.bench, pytest.mark.django_db(transaction=True)]


def test_pick_under_15ms_cpu_with_2000_candidates():
    bulk_tracks(2200, genre="lofi", language="malayalam")  # all pass the prefilter
    room = Room.objects.select_related("current_queue_item__track").get(pk=RoomFactory().pk)
    pick = recommend(room, rng_seed=1)
    assert pick.track is not None and pick.candidates == 2000
    runs = 40
    started = time.process_time()
    for i in range(runs):
        recommend(room, rng_seed=i)
    cpu_ms = (time.process_time() - started) * 1000 / runs
    print(f"recommend cpu={cpu_ms:.1f}ms candidates={pick.candidates}")
    assert cpu_ms < 15
