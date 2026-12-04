"""Autocomplete (FR-1.1, §7.6): lexicon + recent playlists + tracks, merged to ≤ 8 items."""

from apps.catalog.models import SearchCache, Track
from apps.catalog.search import lexicon as lx
from apps.catalog.search.local import ft_terms, fulltext
from apps.catalog.search.parser import fold_token
from apps.core.text import collapse_ws
from apps.core.timeutils import now

MIN_LEN, MAX_LEN = 2, 64
MAX_ITEMS = 8
_COMBO_TAILS = ("lofi", "romantic", "party", "chill", "hits")
_COMPLETABLE = sorted(set(lx.LANGUAGES) | set(lx.MOODS) | set(lx.GENRES))


def _keyword_items(q: str) -> list[dict]:
    words = q.split()
    head, last = words[:-1], words[-1]
    items: list[dict] = []
    for term in _COMPLETABLE:
        if term.startswith(last) and term not in head:
            label = " ".join([*head, term])
            items.append({"type": "keyword", "label": label, "sublabel": "Search"})
            if not head and term in lx.LANGUAGES:
                for tail in _COMBO_TAILS[:2]:
                    items.append(
                        {"type": "keyword", "label": f"{term} {tail}", "sublabel": "Search"}
                    )
        if len(items) >= 3:
            break
    return items


def _playlist_items(q: str) -> list[dict]:
    rows = SearchCache.objects.filter(display_title__istartswith=q, expires_at__gt=now()).order_by(
        "-hit_count"
    )[:3]
    return [
        {
            "type": "playlist",
            "label": sc.display_title,
            "sublabel": "Playlist",
            "search_cache_id": sc.pk,
        }
        for sc in rows
    ]


def _track_items(q: str) -> list[dict]:
    tokens = q.split()
    if len(tokens) == 1:
        prefix = " ".join(fold_token(t) for t in tokens)
        tracks = list(
            Track.objects.filter(search_key__startswith=prefix).only("pk", "title", "artist")[:5]
        )
    else:
        ids = [tid for tid, _ in fulltext(ft_terms(q, prefix=True, required=True), 5)]
        by_id = Track.objects.only("pk", "title", "artist").in_bulk(ids)
        tracks = [by_id[i] for i in ids if i in by_id]
    return [
        {"type": "track", "label": t.title, "sublabel": t.artist, "track_id": t.pk} for t in tracks
    ]


def suggest(raw: str) -> list[dict]:
    q = collapse_ws((raw or "").lower())
    if not (MIN_LEN <= len(q) <= MAX_LEN):
        return []
    merged: list[dict] = []
    seen: set[str] = set()
    for item in [*_keyword_items(q), *_playlist_items(q), *_track_items(q)]:
        label = item["label"].lower()
        if label in seen:
            continue
        seen.add(label)
        merged.append(item)
        if len(merged) >= MAX_ITEMS:
            break
    return merged
