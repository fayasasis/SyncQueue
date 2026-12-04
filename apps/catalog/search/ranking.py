"""Final playlist ordering: relevance + mood/BPM fit + facets + popularity, then variety."""

import math
from collections import defaultdict
from dataclasses import dataclass, field
from difflib import SequenceMatcher

from apps.catalog.models import Track
from apps.catalog.search.parser import ParsedQuery
from apps.catalog.text import fold, primary_artist

MAX_PER_ARTIST = 3
W_TEXT, W_MOOD, W_BPM, W_FACET, W_POP = 0.45, 0.20, 0.15, 0.10, 0.10


@dataclass
class Targets:
    moods: tuple[str, ...] = ()
    bpm: tuple[int, int] | None = None
    energy: float | None = None
    queries: tuple[str, ...] = ()
    origin: dict[int, str] = field(default_factory=dict)


def _moods(track: Track) -> set[str]:
    return {m for m in (track.mood_tags or "").split(",") if m}


def text_relevance(track: Track, texts: list[str]) -> float:
    if not texts:
        return 0.0
    hay = fold(f"{track.title} {track.artist}")
    title = fold(track.title)
    return max(
        max(SequenceMatcher(None, t, hay).ratio(), SequenceMatcher(None, t, title).ratio())
        for t in texts
    )


def mood_fit(track: Track, moods: tuple[str, ...]) -> float:
    if not moods:
        return 0.0
    return len(_moods(track) & set(moods)) / max(1, len(moods))


def bpm_fit(track: Track, bpm: tuple[int, int] | None) -> float:
    if not bpm or track.bpm is None:
        return 0.0
    low, high = bpm
    if low <= track.bpm <= high:
        return 1.0
    distance = min(abs(track.bpm - low), abs(track.bpm - high))
    return max(0.0, 1 - distance / 40)


def facet_match(track: Track, parsed: ParsedQuery) -> float:
    parts = []
    if parsed.languages:
        parts.append(1.0 if track.language in parsed.languages else 0.0)
    if parsed.year_from:
        year = track.release_year or 0
        parts.append(1.0 if parsed.year_from <= year <= (parsed.year_to or year) else 0.0)
    return sum(parts) / len(parts) if parts else 0.0


def score_all(tracks: list[Track], parsed: ParsedQuery, targets: Targets) -> dict[int, float]:
    texts = [fold(t) for t in (*targets.queries, " ".join(parsed.tokens)) if t]
    if parsed.quoted:
        texts.insert(0, fold(parsed.quoted))
    if parsed.by_artist:
        texts.insert(0, fold(" ".join([*parsed.tokens, parsed.by_artist])))
    max_pop = max((t.popularity for t in tracks), default=0)
    moods = targets.moods or parsed.moods
    scores = {}
    for t in tracks:
        pop = math.log1p(t.popularity) / math.log1p(max_pop) if max_pop > 0 else 0.0
        scores[t.pk] = (
            W_TEXT * text_relevance(t, texts)
            + W_MOOD * mood_fit(t, moods)
            + W_BPM * bpm_fit(t, targets.bpm)
            + W_FACET * facet_match(t, parsed)
            + W_POP * pop
        )
    return scores


def rank(tracks: list[Track], parsed: ParsedQuery, targets: Targets, intent: str) -> list[Track]:
    unique = list({t.pk: t for t in tracks}.values())
    scores = score_all(unique, parsed, targets)
    ordered = sorted(unique, key=lambda t: (-scores[t.pk], -t.popularity, t.pk))

    pinned: list[Track] = []
    if intent == "EXACT" and ordered:
        texts = [fold(x) for x in (parsed.quoted, " ".join(parsed.tokens)) if x]
        best = max(ordered, key=lambda t: (text_relevance(t, texts), scores[t.pk]))
        pinned = [best]
        ordered = [t for t in ordered if t.pk != best.pk]

    # Round-robin across originating queries for variety.
    buckets: dict[str, list[Track]] = defaultdict(list)
    for t in ordered:
        buckets[targets.origin.get(t.pk, "")].append(t)
    interleaved: list[Track] = []
    queues = sorted(buckets.values(), key=lambda b: -scores[b[0].pk])
    while any(queues):
        for queue in queues:
            if queue:
                interleaved.append(queue.pop(0))

    per_artist: dict[str, int] = defaultdict(int)
    cap = parsed.limit if parsed.by_artist else MAX_PER_ARTIST  # "songs by X" wants X
    result: list[Track] = []
    for t in [*pinned, *interleaved]:
        artist = fold(primary_artist(t.artist))
        if per_artist[artist] >= cap:
            continue
        per_artist[artist] += 1
        result.append(t)
        if len(result) >= parsed.limit:
            break
    return result
