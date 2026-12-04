import time
from types import SimpleNamespace

import pytest

from apps.catalog import hydrator
from apps.catalog.models import Track
from apps.catalog.providers.base import TrackDTO

pytestmark = pytest.mark.django_db


def dto(source, ext, title="Malare", artist="Vijay Yesudas", stream=True, **kw):
    url = f"https://api.audius.co/v1/tracks/{ext}/stream" if stream else None
    return TrackDTO(source, ext, title, artist, stream_url=url, preview_url=url, **kw)


def provider(name, source, fn):
    return SimpleNamespace(NAME=name, SOURCE=source, search=fn)


@pytest.fixture
def providers(monkeypatch):
    def use(*items):
        monkeypatch.setattr(hydrator, "enabled_providers", lambda: list(items))

    return use


def test_slow_provider_is_cut_by_deadline(providers):
    def slow(q):
        time.sleep(1.0)
        return [dto("ITUNES", "slow")]

    providers(
        provider("audius", "AUDIUS", lambda q: [dto("AUDIUS", f"a-{q}", title=q)]),
        provider("slow", "SLOW", slow),
    )
    started = time.perf_counter()
    tracks, report = hydrator.hydrate(["one", "two"], deadline_s=0.3)
    assert time.perf_counter() - started < 0.9
    assert sorted(t.external_id for t in tracks) == ["a-one", "a-two"]
    assert report.timeouts == 2 and report.degraded


def test_failing_provider_does_not_break_others(providers):
    def boom(q):
        raise RuntimeError("upstream down")

    providers(
        provider("audius", "AUDIUS", lambda q: [dto("AUDIUS", "a1")]), provider("x", "X", boom)
    )
    tracks, report = hydrator.hydrate(["q"])
    assert [t.external_id for t in tracks] == ["a1"]
    assert report.failures == ["x:RuntimeError"]


def test_cross_provider_duplicates_prefer_full_stream(providers):
    providers(
        provider(
            "itunes",
            "ITUNES",
            lambda q: [dto("ITUNES", "i1", "Malare (feat. X)", stream=False, popularity=999)],
        ),
        provider("audius", "AUDIUS", lambda q: [dto("AUDIUS", "a1", "Malare")]),
    )
    tracks, _ = hydrator.hydrate(["malare"])
    assert [(t.source, t.external_id) for t in tracks] == [("AUDIUS", "a1")]
    t = tracks[0]
    assert len(t.feature_vec) == 44 and t.search_key and t.dedupe_key == "malare vijay yesudas"


def test_rehydration_is_idempotent(providers):
    providers(
        provider("audius", "AUDIUS", lambda q: [dto("AUDIUS", "a1"), dto("AUDIUS", "a2", "Other")])
    )
    first, _ = hydrator.hydrate(["q"])
    second, report = hydrator.hydrate(["q"])
    assert [t.pk for t in first] == [t.pk for t in second]
    assert Track.objects.count() == 2
    assert set(report.origin.values()) == {"q"}


def test_itunes_bucket_exhaustion_skips_itunes(providers, settings_syncq):
    settings_syncq(ITUNES_RPM=1)
    calls = []
    providers(provider("itunes", "ITUNES", lambda q: calls.append(q) or []))
    hydrator.hydrate(["a", "b", "c"])
    assert calls == ["a"]
