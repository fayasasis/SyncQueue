from datetime import timedelta

import pytest
from django.core.management import call_command

from apps.catalog.management.commands.purge_search_cache import purge
from apps.catalog.management.commands.seed_catalog import seed_queries
from apps.catalog.models import SearchCache, Track
from apps.catalog.search import cache
from apps.catalog.tests.factories import TrackFactory
from apps.core.timeutils import now
from apps.queue_eng.models import RoomSharedCrate
from apps.rooms.models import Room
from apps.rooms.tests.factories import RoomFactory

pytestmark = pytest.mark.django_db


def _cache(key, expired):
    sc = cache.put(
        key,
        parsed_json={},
        display_title=key,
        intent="ENTITY",
        layer="L2",
        track_ids=[TrackFactory().pk],
        sample_query=key,
    )
    if expired:
        SearchCache.objects.filter(pk=sc.pk).update(expires_at=now() - timedelta(hours=1))
    return sc


def test_purge_keeps_live_crates_and_fresh_rows():
    gone = _cache("gone", expired=True)
    fresh = _cache("fresh", expired=False)
    live = _cache("live", expired=True)
    ended = _cache("ended", expired=True)
    RoomSharedCrate.objects.create(
        room=RoomFactory(), search_cache=live, title="x", last_shared_at=now()
    )
    RoomSharedCrate.objects.create(
        room=RoomFactory(state=Room.State.ENDED),
        search_cache=ended,
        title="y",
        last_shared_at=now(),
    )

    assert purge() == 2
    assert set(SearchCache.objects.values_list("pk", flat=True)) == {fresh.pk, live.pk}
    assert gone.pk not in SearchCache.objects.values_list("pk", flat=True)


def test_seed_queries_cover_all_languages():
    queries = seed_queries()
    assert len(queries) >= 50
    assert {"lofi focus", "hindi 90s", "tamil kuthu", "malayalam melody"} <= set(queries)


def test_seed_dry_run_makes_no_calls(capsys):
    call_command("seed_catalog", "--dry-run", "--limit", "3")
    assert "3 queries (dry run)" in capsys.readouterr().out
    assert Track.objects.count() == 0


def test_recompute_features_rebuilds_vectors():
    t = TrackFactory()
    Track.objects.filter(pk=t.pk).update(feature_vec=[], energy_score=0.0)
    call_command("recompute_features")
    t.refresh_from_db()
    assert len(t.feature_vec) == 44 and t.energy_score > 0
