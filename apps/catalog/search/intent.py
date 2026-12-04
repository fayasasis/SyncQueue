"""Deterministic EXACT / ENTITY / SCENE classification (§7.5)."""

from collections.abc import Callable, Iterable
from difflib import SequenceMatcher

from apps.catalog.search.lexicon import MOODS
from apps.catalog.search.parser import ParsedQuery

EXACT = "EXACT"
ENTITY = "ENTITY"
SCENE = "SCENE"
EXACT_RATIO = 0.85
MAX_ARTIST_LOOKUPS = 3


def _ratio(a: str, b: str) -> float:
    return SequenceMatcher(None, a, b).ratio()


def classify(
    p: ParsedQuery,
    *,
    best_hits: Callable[[str], Iterable[tuple[str, str]]] | None = None,
    artist_exists: Callable[[str], bool] | None = None,
) -> str:
    """``best_hits(text)`` yields (title, artist) candidates; ``artist_exists(token)`` checks
    the catalog. Both default to DB-backed lookups."""
    if best_hits is None or artist_exists is None:
        from apps.catalog.search import local

        best_hits = best_hits or local.best_title_hits
        artist_exists = artist_exists or local.artist_exists

    if p.quoted or p.by_artist:
        return EXACT

    residual = " ".join(p.tokens)
    if residual and len(p.tokens) <= 6:
        for title, artist in best_hits(residual):
            title_l, artist_l = title.lower(), artist.lower()
            if (
                _ratio(residual, title_l) >= EXACT_RATIO
                or _ratio(residual, f"{title_l} {artist_l}") >= EXACT_RATIO
            ):
                return EXACT

    known_artist = False
    for token in [t for t in p.tokens if len(t) >= 3][:MAX_ARTIST_LOOKUPS]:
        if artist_exists(token):
            known_artist = True
            break

    has_entity = bool(p.languages or p.year_from or p.genres or known_artist)
    strong_scene = any(s not in MOODS for s in p.scenes)
    if has_entity and len(p.tokens) <= 3 and not strong_scene:
        return ENTITY
    if len(p.tokens) >= 3 or p.scenes:
        return SCENE
    return ENTITY
