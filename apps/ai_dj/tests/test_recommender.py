from datetime import timedelta

import numpy as np
import pytest

from apps.ai_dj import vectors
from apps.ai_dj.recommender import recommend
from apps.catalog.tests.factories import TrackFactory
from apps.core.timeutils import now
from apps.queue_eng.models import QueueItem
from apps.rooms.models import Room
from apps.rooms.services.advance import advance
from apps.rooms.tests.factories import RoomFactory

pytestmark = pytest.mark.django_db


def finished(room, track, *, end_reason="COMPLETED", vote_score=0, minutes_ago=0):
    t = now() - timedelta(minutes=minutes_ago)
    status = "SKIPPED" if end_reason in ("VOTE_SKIP", "HOST_SKIP") else "PLAYED"
    return QueueItem.objects.create(
        room=room,
        track=track,
        status=status,
        end_reason=end_reason,
        vote_score=vote_score,
        started_at=t - timedelta(minutes=3),
        ended_at=t,
        playback_duration_ms=180_000,
    )


@pytest.mark.parametrize(
    "reason,score,expected",
    [
        ("VOTE_SKIP", 5, -1.5),
        ("HOST_SKIP", 0, -0.5),
        ("COMPLETED", 2, 2.0),
        ("COMPLETED", -1, 0.25),
        ("COMPLETED", 0, 1.0),
    ],
)
def test_base_weights(reason, score, expected):
    item = QueueItem(end_reason=reason, vote_score=score)
    assert vectors.base_weight(item) == expected


def test_taste_decays_and_skips_push_away():
    room = RoomFactory()
    lofi = TrackFactory(genre="lofi", language="malayalam")
    metal = TrackFactory(genre="metal", language="english")
    finished(room, metal, end_reason="VOTE_SKIP", minutes_ago=1)
    finished(room, lofi, vote_score=3, minutes_ago=2)
    taste = vectors.taste_vector(room)
    assert taste @ vectors.from_track(lofi) > taste @ vectors.from_track(metal)


def test_cold_start_chain_falls_back_to_chill_prior():
    room = RoomFactory()
    room = Room.objects.select_related("current_queue_item__track").get(pk=room.pk)
    target = vectors.target_vector(room)
    assert np.allclose(target, vectors.normalize(vectors.CHILL_PRIOR), atol=1e-5)


def test_recommender_excludes_played_and_prefers_similar():
    room = RoomFactory()
    seed = TrackFactory(genre="lofi", language="malayalam", artist="Seed Artist")
    finished(room, seed, vote_score=2)
    similar = TrackFactory(genre="lofi", language="malayalam", artist="Other")
    TrackFactory(genre="metal", language="english", artist="Loud")
    room = Room.objects.select_related("current_queue_item__track").get(pk=room.pk)
    pick = recommend(room, rng_seed=1)
    assert pick.track.pk == similar.pk and pick.track.pk != seed.pk


def test_artist_penalty_changes_winner():
    room = RoomFactory()
    current = QueueItem.objects.create(
        room=room, track=TrackFactory(genre="lofi", language="tamil", artist="Same")
    )
    advance(room.pk, None, "COMPLETED")
    same_artist = TrackFactory(genre="lofi", language="tamil", artist="Same", title="Twin")
    different = TrackFactory(genre="lofi", language="tamil", artist="Fresh", title="Twin B")
    room = Room.objects.select_related("current_queue_item__track").get(pk=room.pk)
    assert room.current_queue_item_id == current.pk
    assert recommend(room, rng_seed=3).track.pk == different.pk != same_artist.pk
