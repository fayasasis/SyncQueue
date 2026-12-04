"""Decide what actually plays and for how long (ADR-04) — DB-only, no network."""

from django.conf import settings

ITUNES_PREVIEW_MS = 30_000


def resolve(track) -> tuple[str, str | None, str | None, int] | None:
    """``(source, url, youtube_video_id, duration_ms)`` or ``None`` when nothing may play."""
    s = settings.SYNCQ
    if track.stream_url:
        return "AUDIUS_STREAM", track.stream_url, None, track.duration_ms or 0
    if s["YOUTUBE_ENABLED"] and track.youtube_video_id:
        return "YOUTUBE", None, track.youtube_video_id, track.duration_ms or 0
    if s["ITUNES_ENABLED"] and track.source == "ITUNES" and track.preview_url:
        duration = min(track.duration_ms or ITUNES_PREVIEW_MS, ITUNES_PREVIEW_MS)
        return "ITUNES_PREVIEW", track.preview_url, None, duration
    return None


def is_playable(track) -> bool:
    return resolve(track) is not None


def playback_url(item) -> tuple[str | None, str | None]:
    """URL / YouTube id for an already-promoted item, honoring its snapshotted source."""
    track = item.track
    if item.playback_source == "YOUTUBE":
        return None, track.youtube_video_id
    if item.playback_source == "ITUNES_PREVIEW":
        return track.preview_url, None
    return track.stream_url, None
