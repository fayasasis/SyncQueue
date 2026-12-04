from datetime import timedelta

import pytest
import responses
from freezegun import freeze_time

from apps.catalog.providers import youtube
from apps.catalog.tests.factories import TrackFactory
from apps.core.timeutils import now
from apps.rooms.services.playback_source import resolve as resolve_source

pytestmark = pytest.mark.django_db
URL = "https://www.googleapis.com/youtube/v3/search"


@pytest.fixture
def yt_on(settings_syncq):
    settings_syncq(YOUTUBE_ENABLED=True, YOUTUBE_API_KEY="k")


def test_disabled_never_calls():
    track = TrackFactory()
    with responses.RequestsMock() as mocked:
        assert youtube.resolve(track) is None
        assert len(mocked.calls) == 0


@responses.activate
def test_resolves_matching_embeddable_video(yt_on):
    track = TrackFactory(title="Malare Mazha", stream_url=None, preview_url=None)
    responses.get(
        URL,
        json={
            "items": [
                {"id": {"videoId": "wrongOne123"}, "snippet": {"title": "Unrelated"}},
                {"id": {"videoId": "abcDEF12345"}, "snippet": {"title": "Malare (Official Audio)"}},
            ]
        },
    )
    assert youtube.resolve(track) == "abcDEF12345"
    track.refresh_from_db()
    assert track.youtube_video_id == "abcDEF12345" and track.youtube_checked_at
    assert "videoEmbeddable=true" in responses.calls[0].request.url
    assert resolve_source(track)[0] == "YOUTUBE"


@responses.activate
def test_miss_is_remembered_for_seven_days(yt_on):
    track = TrackFactory(title="Nothing Like This")
    responses.get(URL, json={"items": []})
    assert youtube.resolve(track) is None
    track.refresh_from_db()
    assert youtube.should_resolve(track) is False
    with freeze_time(now() + timedelta(days=7, minutes=1)):
        assert youtube.should_resolve(track) is True
