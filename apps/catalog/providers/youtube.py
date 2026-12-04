"""Lazy YouTube resolver behind ``YOUTUBE_ENABLED`` (ADR-12, R5). Off by default in V1."""

import logging
import re
from datetime import timedelta

from django.conf import settings

from apps.catalog.models import Track
from apps.catalog.providers.base import safe_get
from apps.catalog.text import fold
from apps.core.ratelimit import YOUTUBE_UNITS, try_acquire
from apps.core.timeutils import now

log = logging.getLogger(__name__)
SEARCH_URL = "https://www.googleapis.com/youtube/v3/search"
SEARCH_COST = 100  # conservative: plan budgets 100 units/search (docs list 1 + 100/day cap)
RECHECK_AFTER = timedelta(days=7)
_VIDEO_ID = re.compile(r"^[A-Za-z0-9_-]{6,16}$")


def should_resolve(track: Track) -> bool:
    s = settings.SYNCQ
    if not (s["YOUTUBE_ENABLED"] and s["YOUTUBE_API_KEY"]) or track.youtube_video_id:
        return False
    return track.youtube_checked_at is None or now() - track.youtube_checked_at >= RECHECK_AFTER


def resolve(track: Track) -> str | None:
    if not should_resolve(track) or not try_acquire(YOUTUBE_UNITS(), cost=SEARCH_COST):
        return None
    video_id = None
    try:
        data = safe_get(
            SEARCH_URL,
            {
                "part": "snippet",
                "type": "video",
                "videoEmbeddable": "true",
                "maxResults": 3,
                "q": f"{track.title} {track.artist} official audio",
                "key": settings.SYNCQ["YOUTUBE_API_KEY"],
            },
        )
        title_tokens = {t for t in fold(track.title).split() if len(t) >= 3}
        for item in (data or {}).get("items", []):
            vid = (item.get("id") or {}).get("videoId", "")
            name = fold((item.get("snippet") or {}).get("title", ""))
            if _VIDEO_ID.match(vid) and (not title_tokens or title_tokens & set(name.split())):
                video_id = vid
                break
    except Exception:
        log.info("youtube_resolve_failed", extra={"track_id": track.pk})
    Track.objects.filter(pk=track.pk).update(youtube_video_id=video_id, youtube_checked_at=now())
    return video_id
