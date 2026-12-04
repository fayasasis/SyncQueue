import pytest
import requests
import responses

from apps.catalog.providers import audius, itunes
from apps.catalog.providers.base import UnsafeURL, enabled_providers, safe_get, validate_media_url

AUDIUS_SEARCH = "https://api.audius.co/v1/tracks/search"


def audius_item(**overrides):
    item = {
        "id": "YmJWK",
        "title": "Rainy Lofi",
        "user": {"name": "Lofi Kerala"},
        "duration": 200,
        "genre": "Lo-Fi",
        "mood": "Peaceful",
        "bpm": 82.4,
        "play_count": 1234,
        "release_date": "2024-05-01T00:00:00",
        "artwork": {"480x480": "https://audius-creator-5.theblueprint.xyz/a.jpg"},
        "is_streamable": True,
        "is_stream_gated": False,
        "is_available": True,
        "is_delete": False,
        "is_unlisted": False,
    }
    return {**item, **overrides}


@pytest.fixture(autouse=True)
def _reset_host():
    audius.reset()
    yield
    audius.reset()


@responses.activate
def test_audius_mapping_and_gating():
    responses.get("https://api.audius.co", json={"data": ["https://api.audius.co"]})
    responses.get(
        AUDIUS_SEARCH,
        json={
            "data": [
                audius_item(),
                audius_item(id="g1", is_stream_gated=True),
                audius_item(id="s1", is_streamable=False),
                audius_item(id="d1", is_delete=True),
                audius_item(id="u1", is_unlisted=True),
                audius_item(id="a1", is_available=False),
            ]
        },
    )
    (dto,) = audius.search("rain lofi")
    assert (dto.external_id, dto.artist, dto.duration_ms, dto.popularity) == (
        "YmJWK",
        "Lofi Kerala",
        200_000,
        1234,
    )
    assert (dto.provider_bpm, dto.provider_moods, dto.release_year) == (82, ["Peaceful"], 2024)
    assert dto.stream_url == "https://api.audius.co/v1/tracks/YmJWK/stream?app_name=SyncQueue"
    assert dto.artwork_url == ""  # PROVIDER_ARTWORK_ENABLED=0
    assert "app_name=SyncQueue" in responses.calls[1].request.url


@responses.activate
def test_audius_timeout_returns_empty_and_rotates_host():
    responses.get(
        "https://api.audius.co",
        json={"data": ["https://discovery-a.audius.co", "https://discovery-b.audius.co"]},
    )
    responses.get("https://discovery-a.audius.co/v1/tracks/search", body=requests.Timeout())
    responses.get("https://discovery-b.audius.co/v1/tracks/search", body=requests.Timeout())
    first = audius.host()
    assert audius.search("x") == []
    assert audius.host() != first


@responses.activate
def test_audius_discovery_rejects_non_allowlisted_hosts():
    responses.get(
        "https://api.audius.co", json={"data": ["https://evil.example.com", "http://x.audius.co"]}
    )
    assert audius.host() == "https://api.audius.co"


@responses.activate
def test_itunes_mapping(settings_syncq):
    settings_syncq(ITUNES_ENABLED=True, PROVIDER_ARTWORK_ENABLED=True)
    responses.get(
        "https://itunes.apple.com/search",
        json={
            "results": [
                {
                    "trackId": 1,
                    "trackName": "Malare",
                    "artistName": "Vijay Yesudas",
                    "collectionName": "Premam",
                    "primaryGenreName": "Indian Pop",
                    "releaseDate": "2015-05-29T07:00:00Z",
                    "trackExplicitness": "notExplicit",
                    "artworkUrl100": "https://is1-ssl.mzstatic.com/image/100x100bb.jpg",
                    "previewUrl": "https://audio-ssl.itunes.apple.com/p.m4a",
                    "trackTimeMillis": 270000,
                },
                {
                    "trackId": 2,
                    "trackName": "No Preview",
                    "previewUrl": "https://evil.example/p.m4a",
                },
            ]
        },
    )
    (dto,) = itunes.search("malare")
    assert dto.artwork_url.endswith("600x600bb.jpg")
    assert (dto.release_year, dto.genre, dto.stream_url, dto.duration_ms) == (
        2015,
        "Indian Pop",
        None,
        270000,
    )


def test_itunes_disabled_makes_no_calls():
    with responses.RequestsMock() as mocked:
        assert itunes.search("x") == []
        assert len(mocked.calls) == 0


def test_enabled_providers_excludes_itunes_by_default(settings_syncq):
    assert [p.NAME for p in enabled_providers()] == ["audius"]
    settings_syncq(ITUNES_ENABLED=True)
    assert [p.NAME for p in enabled_providers()] == ["audius", "itunes"]


@pytest.mark.parametrize(
    "url",
    ["http://api.audius.co/v1", "https://evil.example.com/x", "ftp://api.audius.co"],
)
def test_safe_get_rejects_unsafe_urls(url):
    with pytest.raises(UnsafeURL):
        safe_get(url)


@responses.activate
def test_safe_get_caps_body_and_refuses_redirects():
    responses.get("https://api.audius.co/big", body=b"x" * (1024 * 1024 + 10))
    with pytest.raises(UnsafeURL):
        safe_get("https://api.audius.co/big")
    responses.get(
        "https://api.audius.co/redir", status=302, headers={"Location": "https://evil.example"}
    )
    with pytest.raises(UnsafeURL):
        safe_get("https://api.audius.co/redir")


def test_validate_media_url():
    assert validate_media_url("https://api.audius.co/v1/tracks/x/stream", "AUDIUS")
    assert validate_media_url("https://creatornode.evil.co/x", "AUDIUS") is None
    assert validate_media_url("http://api.audius.co/x", "AUDIUS") is None
    assert validate_media_url("https://audio-ssl.itunes.apple.com/p.m4a", "ITUNES")
    assert validate_media_url("https://itunes.apple.com.evil.com/p", "ITUNES") is None
