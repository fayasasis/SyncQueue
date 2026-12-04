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
