import pytest
from rest_framework import status

from apps.accounts.tests.factories import UserFactory
from apps.catalog import suggest
from apps.catalog.search import cache
from apps.catalog.tests.factories import TrackFactory


@pytest.mark.django_db(transaction=True)
def test_suggest_merges_keywords_playlists_and_tracks():
    track = TrackFactory(title="Malare Mazha", artist="Vijay Yesudas", language="malayalam")
    sc = cache.put(
        "lang:malayalam|n:25",
        parsed_json={},
        display_title="Malayalam Melodies",
        intent="ENTITY",
        layer="L2",
        track_ids=[track.pk],
        sample_query="malayalam",
    )

    items = suggest.suggest("mala")
    types = [i["type"] for i in items]
    assert items[0] == {"type": "keyword", "label": "malayalam", "sublabel": "Search"}
    assert {"playlist", "track"} <= set(types)
    assert any(i.get("search_cache_id") == sc.pk for i in items)
    assert any(i.get("track_id") == track.pk for i in items)
    assert len(items) <= 8

    multi = suggest.suggest("malare vij")
    assert any(i.get("track_id") == track.pk for i in multi)


@pytest.mark.parametrize("q", ["", "a", "x" * 65])
def test_suggest_ignores_out_of_range_queries(q):
    assert suggest.suggest(q) == []


@pytest.mark.django_db
def test_suggest_endpoint_headers(auth_client):
    res = auth_client(UserFactory()).get("/api/catalog/suggest/?q=lof")
    assert res.status_code == status.HTTP_200_OK
    assert res.data["items"][0]["label"] == "lofi"
    assert res["Cache-Control"] == "private, max-age=30"
    assert "suggest;dur=" in res["Server-Timing"]


@pytest.mark.django_db
def test_track_detail_hides_disabled_artwork_and_itunes_preview(auth_client, settings_syncq):
    itunes = TrackFactory(
        source="ITUNES",
        artwork_url="https://is1.mzstatic.com/a.jpg",
        preview_url="https://audio.itunes.apple.com/p.m4a",
        stream_url=None,
    )
    client = auth_client(UserFactory())
    data = client.get(f"/api/catalog/tracks/{itunes.pk}/").data
    assert data["artwork_url"] == "" and data["preview_url"] is None
    assert data["has_full_stream"] is False and len(data["mood_tags"]) >= 1

    settings_syncq(ITUNES_ENABLED=True, PROVIDER_ARTWORK_ENABLED=True)
    data = client.get(f"/api/catalog/tracks/{itunes.pk}/").data
    assert data["artwork_url"].startswith("https://") and data["preview_url"]


@pytest.mark.django_db
def test_playlist_endpoint_returns_ordered_tracks(auth_client):
    a, b = TrackFactory(), TrackFactory()
    sc = cache.put(
        "k",
        parsed_json={"limit": 25},
        display_title="Mix",
        intent="ENTITY",
        layer="L2",
        track_ids=[b.pk, a.pk],
        sample_query="mix",
    )
    data = auth_client(UserFactory()).get(f"/api/catalog/playlists/{sc.pk}/").data
    assert [t["id"] for t in data["tracks"]] == [b.pk, a.pk]
    assert data["display_title"] == "Mix"
