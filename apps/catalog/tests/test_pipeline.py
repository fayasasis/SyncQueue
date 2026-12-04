from types import SimpleNamespace

import pytest
import responses

from apps.accounts.tests.factories import UserFactory
from apps.catalog import hydrator
from apps.catalog.models import SearchCache
from apps.catalog.providers.base import TrackDTO
from apps.catalog.search import llm, pipeline
from apps.catalog.tests.factories import TrackFactory
from apps.queue_eng.models import RoomSharedCrate
from apps.rooms.models import RoomEvent
from apps.rooms.tests.factories import MembershipFactory, RoomFactory


def fake_audius(calls=None, n=8):
    def search(q):
        if calls is not None:
            calls.append(q)
        slug = "-".join(q.split())
        return [
            TrackDTO(
                "AUDIUS",
                f"{slug}-{i}",
                f"{q.title()} {i}",
                f"Artist {i}",
                genre="Lo-Fi",
                stream_url=f"https://api.audius.co/v1/tracks/{slug}-{i}/stream",
                popularity=i,
            )
            for i in range(n)
        ]

    return SimpleNamespace(NAME="audius", SOURCE="AUDIUS", search=search)


@pytest.fixture
def audius_calls(monkeypatch):
    calls: list[str] = []
    monkeypatch.setattr(hydrator, "enabled_providers", lambda: [fake_audius(calls)])
    return calls


@pytest.fixture
def no_providers(monkeypatch):
    monkeypatch.setattr(hydrator, "enabled_providers", lambda: [])


@pytest.mark.django_db(transaction=True)
def test_exact_title_comes_first(no_providers):
    TrackFactory(title="Smooth Like Butter", artist="BTS", language="korean")
    TrackFactory(title="Butter Chicken Blues", artist="Someone")
    result = pipeline.run("Smooth Like Butter")
    assert result.intent == "EXACT"
    assert result.tracks[0].title == "Smooth Like Butter"


@pytest.mark.django_db
def test_entity_title_mentions_language(audius_calls):
    result = pipeline.run("Malayalam 2026 romantic Tovino song list")
    assert result.intent == "ENTITY" and "Malayalam" in result.search_cache.display_title
    assert audius_calls[0] == "tovino malayalam romantic 2026"


@pytest.mark.django_db
def test_requested_limit_is_respected(monkeypatch):
    monkeypatch.setattr(hydrator, "enabled_providers", lambda: [fake_audius(n=20)])
    result = pipeline.run("late night coding vibe 50 songs")
    assert result.parsed.limit == 50
    assert 20 < len(result.tracks) <= 50


@pytest.mark.django_db
def test_scene_with_llm_uses_l3(audius_calls, settings_syncq):
    settings_syncq(LLM_ENABLED=True, LLM_API_KEY="k")
    llm.set_provider(
        llm.FakeLLMProvider(
            {
                "playlist_title": "3 AM Highway Drive",
                "queries": ["night drive synthwave", "retrowave", "dark synth", "highway"],
                "mood_tags": ["dreamy"],
                "target_bpm": [90, 115],
                "energy": 0.4,
            }
        )
    )
    try:
        result = pipeline.run("songs for a 3:00 a.m. driving")
    finally:
        llm.set_provider(None)
    assert (result.intent, result.layer, result.search_cache.display_title) == (
        "SCENE",
        "L3",
        "3 AM Highway Drive",
    )
    assert audius_calls == ["night drive synthwave", "retrowave", "dark synth", "highway"]


@pytest.mark.django_db
def test_scene_without_llm_uses_l2_expansion(audius_calls):
    result = pipeline.run("songs for a 3:00 a.m. driving")
    assert (result.intent, result.layer, result.llm_fallback) == ("SCENE", "L2", "disabled")
    assert result.search_cache.display_title == "Late Night Drive"
    assert "late night chill" in audius_calls


@pytest.mark.django_db
def test_repeat_search_is_cached_with_zero_http(audius_calls):
    first = pipeline.run("tovino romantic songs 2026 malayalam")
    calls_after_first = len(audius_calls)
    with responses.RequestsMock() as mocked:
        again = pipeline.run("romantic malayalam 2026 tovino songs")
        assert len(mocked.calls) == 0
    assert again.cached and again.search_cache.pk == first.search_cache.pk
    assert [t.pk for t in again.tracks] == [t.pk for t in first.tracks]
    assert len(audius_calls) == calls_after_first


@pytest.mark.django_db
def test_empty_result_is_degraded_and_not_cached(no_providers):
    result = pipeline.run("zzqx unknown words")
    assert result.tracks == [] and result.search_cache is None
    assert result.warnings == ["UPSTREAM_DEGRADED"]
    assert SearchCache.objects.count() == 0


@pytest.mark.django_db
def test_search_api_publishes_crate_for_members(auth_client, audius_calls):
    room = RoomFactory()
    a = MembershipFactory(room=room)
    b = MembershipFactory(room=room)
    outsider = UserFactory()

    denied = auth_client(outsider).post(
        "/api/catalog/search/", {"q": "lofi", "room_code": room.display_code}, format="json"
    )
    assert denied.status_code == 403 and denied.data["error"]["code"] == "NOT_A_MEMBER"

    res = auth_client(a.user).post(
        "/api/catalog/search/", {"q": "rainy day lofi", "room_code": room.code}, format="json"
    )
    assert res.status_code == 200 and res.data["crate_id"]
    assert res.data["tracks"] and "parse;dur=" in res["Server-Timing"]

    crates = auth_client(b.user).get(f"/api/rooms/{room.code}/crates/").data["results"]
    assert [c["id"] for c in crates] == [res.data["crate_id"]]
    detail = auth_client(b.user).get(f"/api/rooms/{room.code}/crates/{crates[0]['id']}/").data
    assert len(detail["tracks"]) == crates[0]["track_count"]
    assert detail["tracks"][0]["in_queue"] is False

    again = auth_client(a.user).post(
        "/api/catalog/search/", {"q": "lofi rainy day", "room_code": room.code}, format="json"
    )
    assert again.data["cached"] and again.data["crate_id"] == res.data["crate_id"]
    assert RoomSharedCrate.objects.filter(room=room).count() == 1
    assert RoomEvent.objects.filter(room=room, type="SEARCHED").count() == 2

    listener_delete = auth_client(b.user).delete(
        f"/api/rooms/{room.code}/crates/{res.data['crate_id']}/"
    )
    assert listener_delete.status_code == 403
    host_delete = auth_client(room.host).delete(
        f"/api/rooms/{room.code}/crates/{res.data['crate_id']}/"
    )
    assert host_delete.status_code == 204
    assert SearchCache.objects.filter(pk=res.data["search_cache_id"]).exists()


@pytest.mark.django_db
def test_search_validates_query_length(auth_client):
    client = auth_client(UserFactory())
    assert client.post("/api/catalog/search/", {"q": ""}, format="json").status_code == 400
    assert client.post("/api/catalog/search/", {"q": "x" * 201}, format="json").status_code == 400
