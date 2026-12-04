"""44-dim feature vectors (§7.8): bpm(1) + energy(1) + moods(12) + genres(16) + languages(14)."""

import math
from collections.abc import Iterable

import numpy as np

from apps.catalog.search.lexicon import GENRES, LANGUAGES, MOODS

DIM = 2 + len(MOODS) + len(GENRES) + len(LANGUAGES)
MOOD_OFFSET = 2
GENRE_OFFSET = MOOD_OFFSET + len(MOODS)
LANG_OFFSET = GENRE_OFFSET + len(GENRES)


def build(
    bpm: int | None,
    energy: float | None,
    moods: Iterable[str],
    genre: str | None,
    language: str | None,
) -> np.ndarray:
    v = np.zeros(DIM, dtype=np.float32)
    v[0] = (min(max(bpm or 100, 60), 180) - 60) / 120
    v[1] = (0.5 if energy is None else energy) * 1.5
    known = [m for m in dict.fromkeys(moods) if m in MOODS]
    if known:
        v[[MOOD_OFFSET + MOODS.index(m) for m in known]] = 1.0 / math.sqrt(len(known))
    if genre in GENRES:
        v[GENRE_OFFSET + GENRES.index(genre)] = 0.8
    if language in LANGUAGES:
        v[LANG_OFFSET + LANGUAGES.index(language)] = 1.2
    norm = float(np.linalg.norm(v))
    return v / norm if norm else v


def to_list(v: np.ndarray) -> list[float]:
    return [round(float(x), 6) for x in v]


def from_track(track) -> np.ndarray:
    if track.feature_vec and len(track.feature_vec) == DIM:
        return np.asarray(track.feature_vec, dtype=np.float32)
    moods = [m for m in (track.mood_tags or "").split(",") if m]
    return build(track.bpm, track.energy_score, moods, track.genre, track.language)


def normalize(v: np.ndarray) -> np.ndarray:
    norm = float(np.linalg.norm(v))
    return v / norm if norm else v


HISTORY = 50
DECAY = 0.93
CHILL_PRIOR = build(85, 0.3, ["chill"], "lofi", None)


REACTION_BONUS = 0.4
MAX_REACTION_BONUS = 2.0


def base_weight(item) -> float:
    if item.end_reason == "VOTE_SKIP":
        return -1.5
    # Live reactions are a softer "more like this" than votes; a vote-skip still wins.
    bonus = min(REACTION_BONUS * sum((item.reaction_counts or {}).values()), MAX_REACTION_BONUS)
    if item.end_reason == "HOST_SKIP":
        return -0.5 + bonus / 2
    if item.vote_score > 0:
        return 2.0 + bonus
    if item.vote_score < 0:
        return 0.25 + bonus / 2
    return 1.0 + bonus


def taste_vector(room) -> np.ndarray | None:
    from apps.queue_eng.models import QueueItem

    history = list(
        QueueItem.objects.filter(room=room, status__in=["PLAYED", "SKIPPED"])
        .select_related("track")
        .order_by("-ended_at", "-pk")[:HISTORY]
    )
    if not history:
        return None
    weights = np.array(
        [base_weight(it) * DECAY**k for k, it in enumerate(history)], dtype=np.float32
    )
    matrix = np.array([from_track(it.track) for it in history], dtype=np.float32)
    total = float(np.abs(weights).sum())
    return (weights @ matrix) / total if total else None


def crate_centroid(room) -> np.ndarray | None:
    from apps.catalog.search.cache import ordered_tracks
    from apps.queue_eng.models import RoomSharedCrate

    crate = RoomSharedCrate.objects.filter(room=room).order_by("-last_shared_at").first()
    if crate is None:
        return None
    tracks = ordered_tracks(crate.search_cache_id)[:25]
    if not tracks:
        return None
    return normalize(np.mean([from_track(t) for t in tracks], axis=0))


def target_vector(room) -> np.ndarray:
    current_item = room.current_queue_item
    current = from_track(current_item.track) if current_item is not None else None
    taste = taste_vector(room)
    if taste is None:  # cold start chain (?7.9)
        taste = current if current is not None else crate_centroid(room)
        if taste is None:
            taste = CHILL_PRIOR
    blended = 0.7 * taste + 0.3 * (current if current is not None else taste)
    from apps.ai_dj import vibe  # chat "@dj" requests steer the blend for 15 minutes

    return vibe.apply(normalize(blended.astype(np.float32)), room)


def top_blocks(v: np.ndarray) -> tuple[str | None, str | None, str | None]:
    """Strongest (language, mood, genre) in a vector; used for refill seed queries."""
    langs = v[LANG_OFFSET : LANG_OFFSET + len(LANGUAGES)]
    moods = v[MOOD_OFFSET : MOOD_OFFSET + len(MOODS)]
    genres = v[GENRE_OFFSET : GENRE_OFFSET + len(GENRES)]
    pick = lambda block, names: names[int(np.argmax(block))] if block.max() > 0 else None  # noqa: E731
    return pick(langs, LANGUAGES), pick(moods, MOODS), pick(genres, GENRES)
