"""Layer 1: MySQL read-through cache of finished playlists (FR-1.3)."""

import threading
import time
from collections import Counter
from dataclasses import dataclass
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import F

from apps.catalog.models import SearchCache, SearchCacheTrack, Track
from apps.core.db import retry_on_deadlock
from apps.core.timeutils import now

HIT_FLUSH_INTERVAL_S = 30.0

# hit_count only ranks suggestions, so increments are buffered per process and flushed in
# batches instead of adding a durable write to every cache read.
_pending_hits: Counter[int] = Counter()
_hits_lock = threading.Lock()
_last_flush = time.monotonic()


def record_hit(search_cache_id: int) -> None:
    global _last_flush
    with _hits_lock:
        _pending_hits[search_cache_id] += 1
        due = time.monotonic() - _last_flush >= HIT_FLUSH_INTERVAL_S
    if due:
        flush_hits()


def flush_hits() -> int:
    global _last_flush
    with _hits_lock:
        pending = dict(_pending_hits)
        _pending_hits.clear()
        _last_flush = time.monotonic()
    for pk, count in pending.items():
        SearchCache.objects.filter(pk=pk).update(hit_count=F("hit_count") + count)
    return len(pending)


@dataclass
class CachedPlaylist:
    cache: SearchCache
    tracks: list[Track]


def ordered_tracks(search_cache_id: int) -> list[Track]:
    rows = (
        SearchCacheTrack.objects.filter(search_cache_id=search_cache_id)
        .select_related("track")
        .order_by("position")
    )
    return [row.track for row in rows]


def get(key: str) -> CachedPlaylist | None:
    sc = SearchCache.objects.filter(normalized_key=key, expires_at__gt=now()).first()
    if sc is None:
        return None
    record_hit(sc.pk)
    return CachedPlaylist(sc, ordered_tracks(sc.pk))


@retry_on_deadlock
def put(
    key: str,
    *,
    parsed_json: dict,
    display_title: str,
    intent: str,
    layer: str,
    track_ids: list[int],
    sample_query: str,
) -> SearchCache:
    """Insert or refresh (never duplicate) a cache row and its ordered track list."""
    ttl = timedelta(hours=settings.SYNCQ["SEARCH_CACHE_TTL_H"])
    with transaction.atomic():
        sc, created = SearchCache.objects.select_for_update().get_or_create(
            normalized_key=key,
            defaults={
                "sample_query": sample_query[:255],
                "display_title": display_title[:120],
                "intent_type": intent,
                "parsed_json": parsed_json,
                "layer_used": layer,
                "expires_at": now() + ttl,
            },
        )
        if not created:
            sc.display_title = display_title[:120]
            sc.intent_type = intent
            sc.parsed_json = parsed_json
            sc.layer_used = layer
            sc.expires_at = now() + ttl
            sc.save(
                update_fields=[
                    "display_title",
                    "intent_type",
                    "parsed_json",
                    "layer_used",
                    "expires_at",
                ]
            )
            SearchCacheTrack.objects.filter(search_cache=sc).delete()
        unique_ids = list(dict.fromkeys(track_ids))
        SearchCacheTrack.objects.bulk_create(
            [
                SearchCacheTrack(search_cache=sc, track_id=tid, position=i)
                for i, tid in enumerate(unique_ids)
            ]
        )
    return sc
