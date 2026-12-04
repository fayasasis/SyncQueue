"""iTunes Search adapter — built and tested, but never called while ``ITUNES_ENABLED=0``
(the V1 default; Apple's preview terms are not cleared, see docs/spikes.md)."""

from django.conf import settings

from apps.catalog.providers.base import PER_CALL_TIMEOUT_S, TrackDTO, safe_get, validate_media_url

NAME = "itunes"
SOURCE = "ITUNES"
SEARCH_URL = "https://itunes.apple.com/search"


def to_dto(item: dict, query: str = "") -> TrackDTO | None:
    if not isinstance(item, dict) or not item.get("trackId") or not item.get("trackName"):
        return None
    artwork = ""
    if settings.SYNCQ["PROVIDER_ARTWORK_ENABLED"]:
        raw = (item.get("artworkUrl100") or "").replace("100x100", "600x600")
        artwork = validate_media_url(raw, SOURCE) or ""
    try:
        year = int(str(item.get("releaseDate") or "")[:4]) or None
    except ValueError:
        year = None
    return TrackDTO(
        source=SOURCE,
        external_id=str(item["trackId"]),
        title=str(item["trackName"])[:255],
        artist=str(item.get("artistName") or "Unknown")[:255],
        album=str(item.get("collectionName") or "")[:255],
        genre=str(item.get("primaryGenreName") or "")[:64],
        release_year=year,
        explicit=item.get("trackExplicitness") == "explicit",
        artwork_url=artwork,
        preview_url=validate_media_url(item.get("previewUrl"), SOURCE),
        stream_url=None,
        duration_ms=int(item.get("trackTimeMillis") or 0),
        query=query,
    )


def search(term: str, limit: int = 25) -> list[TrackDTO]:
    """Never raises. The caller acquires the shared ``itunes`` bucket token beforehand."""
    if not settings.SYNCQ["ITUNES_ENABLED"]:
        return []
    params = {
        "term": term,
        "country": settings.SYNCQ["ITUNES_COUNTRY"],
        "media": "music",
        "entity": "song",
        "limit": limit,
    }
    try:
        data = safe_get(SEARCH_URL, params, PER_CALL_TIMEOUT_S)
    except Exception:
        return []
    results = data.get("results", []) if isinstance(data, dict) else []
    dtos = (to_dto(item, term) for item in results[:limit])
    return [d for d in dtos if d is not None and d.preview_url]
