from datetime import timedelta

import pytest

from apps.catalog.models import SearchCache, SearchCacheTrack
from apps.catalog.search import cache
from apps.catalog.tests.factories import TrackFactory, bulk_tracks
from apps.core.timeutils import now

pytestmark = pytest.mark.django_db


def _put(key, ids):
    return cache.put(
        key,
        parsed_json={"limit": 25},
        display_title="Night Drive",
        intent="SCENE",
        layer="L2",
        track_ids=ids,
        sample_query="night drive",
    )


def test_put_then_get_preserves_order_and_counts_hits():
    tracks = bulk_tracks(4)
    ids = [tracks[2].pk, tracks[0].pk, tracks[3].pk]
    sc = _put("scene:night_drive|n:25", ids)

    hit = cache.get("scene:night_drive|n:25")
    assert [t.pk for t in hit.tracks] == ids
    cache.get("scene:night_drive|n:25")
    assert SearchCache.objects.get(pk=sc.pk).hit_count == 0
    cache.flush_hits()
    assert SearchCache.objects.get(pk=sc.pk).hit_count == 2
    assert cache.get("missing") is None


def test_put_refreshes_expired_row_instead_of_duplicating():
    a, b = TrackFactory(), TrackFactory()
    sc = _put("k", [a.pk])
    SearchCache.objects.filter(pk=sc.pk).update(expires_at=now() - timedelta(hours=1))
    assert cache.get("k") is None

    again = _put("k", [b.pk, b.pk])
    assert again.pk == sc.pk and again.expires_at > now()
    assert list(
        SearchCacheTrack.objects.filter(search_cache=sc).values_list("track_id", flat=True)
    ) == [b.pk]
