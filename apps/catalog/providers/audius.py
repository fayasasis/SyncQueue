"""Audius adapter (enabled in V1; see docs/spikes.md)."""

import random
import threading
import time

from django.conf import settings

from apps.catalog.providers.base import (
    PER_CALL_TIMEOUT_S,
    TrackDTO,
    is_api_host,
    safe_get,
    validate_media_url,
)

NAME = "audius"
SOURCE = "AUDIUS"
DISCOVERY_URL = "https://api.audius.co"
GATEWAY = "https://api.audius.co"
HOST_TTL_S = 600

_lock = threading.Lock()
_host_cache: dict[str, float | str | None] = {"host": None, "at": 0.0}


def _app_name() -> str:
    return settings.SYNCQ["AUDIUS_APP_NAME"]


def host(*, refresh: bool = False) -> str:
    with _lock:
        fresh = time.monotonic() - float(_host_cache["at"] or 0) < HOST_TTL_S
        if _host_cache["host"] and fresh and not refresh:
            return str(_host_cache["host"])
    chosen = GATEWAY
    try:
        data = safe_get(DISCOVERY_URL, timeout=2.0)
        hosts = [h.rstrip("/") for h in (data or {}).get("data", []) if isinstance(h, str)]
        hosts = [h for h in hosts if h.startswith("https://") and is_api_host(h[8:].split("/")[0])]
        current = _host_cache["host"]
        if refresh and current in hosts and len(hosts) > 1:
            hosts.remove(current)
        if hosts:
            chosen = random.choice(hosts)
    except Exception:  # discovery failure: fall back to the gateway
        chosen = GATEWAY
    with _lock:
        _host_cache.update(host=chosen, at=time.monotonic())
    return chosen


def stream_url(track_id: str) -> str:
    return f"{GATEWAY}/v1/tracks/{track_id}/stream?app_name={_app_name()}"


def _playable(item: dict) -> bool:
    return not (
        item.get("is_streamable") is False
        or item.get("is_stream_gated")
        or item.get("is_available") is False
        or item.get("is_delete")
        or item.get("is_unlisted")
    )


def _year(value) -> int | None:
    try:
        year = int(str(value)[:4])
    except (TypeError, ValueError):
        return None
    return year if 1900 <= year <= 2100 else None


def to_dto(item: dict, query: str = "") -> TrackDTO | None:
    if not isinstance(item, dict) or not item.get("id") or not item.get("title"):
        return None
    if not _playable(item):
        return None
    url = validate_media_url(stream_url(str(item["id"])), SOURCE)
    artwork = ""
    if settings.SYNCQ["PROVIDER_ARTWORK_ENABLED"]:
        art = item.get("artwork") or {}
        artwork = (art.get("480x480") or "") if isinstance(art, dict) else ""
    try:
        bpm = int(round(float(item["bpm"]))) if item.get("bpm") else None
    except (TypeError, ValueError):
        bpm = None
    user = item.get("user") or {}
    mood = item.get("mood")
    return TrackDTO(
        source=SOURCE,
        external_id=str(item["id"])[:128],
        title=str(item["title"])[:255],
        artist=str(user.get("name") or user.get("handle") or "Unknown")[:255],
        genre=str(item.get("genre") or "")[:64],
        release_year=_year(item.get("release_date")),
        artwork_url=artwork[:500],
        preview_url=url,
        stream_url=url,
        duration_ms=int(item.get("duration") or 0) * 1000,
        popularity=int(item.get("play_count") or 0),
        provider_moods=[mood] if isinstance(mood, str) and mood else [],
        provider_bpm=bpm,
        query=query,
    )


def search(term: str, limit: int = 25) -> list[TrackDTO]:
    """Never raises: any failure yields ``[]`` (the host is rotated on failure)."""
    params = {"query": term, "app_name": _app_name(), "limit": limit}
    if settings.SYNCQ["AUDIUS_API_KEY"]:
        params["api_key"] = settings.SYNCQ["AUDIUS_API_KEY"]
    try:
        data = safe_get(f"{host()}/v1/tracks/search", params, PER_CALL_TIMEOUT_S)
    except Exception:
        host(refresh=True)
        return []
    items = (data or {}).get("data") or [] if isinstance(data, dict) else []
    dtos = (to_dto(item, term) for item in items[:limit])
    return [d for d in dtos if d is not None]


def reset() -> None:
    with _lock:
        _host_cache.update(host=None, at=0.0)
