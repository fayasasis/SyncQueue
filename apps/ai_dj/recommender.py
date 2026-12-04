"""Cosine-similarity recommender for Auto-DJ (FR-5.2, §7.9 Candidates & Score)."""

import random
import threading
import time
from collections import Counter
from dataclasses import dataclass

import numpy as np
from django.conf import settings
from django.db.models import Q

from apps.ai_dj import vectors, vibe
from apps.catalog.models import Track
from apps.queue_eng.models import QueueItem

MAX_CANDIDATES = 2000
MIN_POOL = 30
# Explicit chat requests ("@dj more punjabi party") act as soft filters on top of similarity.
REQUEST_BOOST = {"languages": 0.30, "genres": 0.15, "moods": 0.10}


class VectorCache:
    """Per-process track vectors. They only change via ``recompute_features``, so a bounded
    cache refreshed hourly avoids decoding ~2 000 JSON vectors (~0.9 MB) on every pick."""

    MAX_ITEMS = 100_000
    TTL_S = 3600

    def __init__(self) -> None:
        self._vectors: dict[int, np.ndarray] = {}
        self._loaded_at = time.monotonic()
        self._lock = threading.Lock()

    def get_many(self, ids: list[int]) -> dict[int, np.ndarray]:
        with self._lock:
            if (
                time.monotonic() - self._loaded_at > self.TTL_S
                or len(self._vectors) > self.MAX_ITEMS
            ):
                self._vectors.clear()
                self._loaded_at = time.monotonic()
            missing = [i for i in ids if i not in self._vectors]
        if missing:
            fetched = {
                pk: np.asarray(vec, dtype=np.float32)
                for pk, vec in Track.objects.filter(pk__in=missing).values_list("pk", "feature_vec")
                if vec and len(vec) == vectors.DIM
            }
            with self._lock:
                self._vectors.update(fetched)
        with self._lock:
            return {i: self._vectors[i] for i in ids if i in self._vectors}

    def clear(self) -> None:
        with self._lock:
            self._vectors.clear()


VECTORS = VectorCache()


@dataclass
class Pick:
    track: Track | None
    score: float
    candidates: int
    target: np.ndarray


def playable_q() -> Q:
    s = settings.SYNCQ
    q = Q(stream_url__isnull=False) & ~Q(stream_url="")
    if s["YOUTUBE_ENABLED"]:
        q |= Q(youtube_video_id__isnull=False) & ~Q(youtube_video_id="")
    if s["ITUNES_ENABLED"]:
        q |= Q(source="ITUNES", preview_url__isnull=False)
    return q


def _room_history(room):
    return list(
        QueueItem.objects.filter(room=room)
        .exclude(status=QueueItem.Status.REMOVED)
        .values(
            "track_id", "status", "end_reason", "started_at", "track__artist", "track__language"
        )
        .order_by("-started_at", "-pk")[:500]
    )


def recommend(room, rng_seed: int | None = None) -> Pick:
    target = vectors.target_vector(room)
    history = _room_history(room)
    excluded = {h["track_id"] for h in history}
    skipped = {h["track_id"] for h in history if h["end_reason"] == "VOTE_SKIP"}
    played = [h for h in history if h["status"] in ("PLAYED", "SKIPPED")]
    last_artists = {h["track__artist"] for h in played[:5]}
    current = room.current_queue_item.track if room.current_queue_item_id else None

    top_langs = [
        lang
        for lang, _ in Counter(
            h["track__language"] for h in history if h["track__language"]
        ).most_common(2)
    ]
    energy = float(target[1] / 1.5) if target[1] else 0.5
    lang, mood, _ = vectors.top_blocks(target)
    prefilter = Q(energy_score__range=(energy - 0.25, energy + 0.25))
    if top_langs or lang:
        prefilter |= Q(language__in=top_langs or [lang])
    if mood:
        prefilter |= Q(mood_tags__contains=mood)
    asked = vibe.active(room)
    if asked["languages"]:
        prefilter |= Q(language__in=asked["languages"])
    if asked["genres"]:
        prefilter |= Q(genre__in=asked["genres"])
    for m in asked["moods"]:
        prefilter |= Q(mood_tags__contains=m)
    fields = ("pk", "artist", "popularity")
    if any(asked.values()):  # facet columns only when a request needs them (hot path stays lean)
        fields += ("language", "genre", "mood_tags")

    base = Track.objects.filter(playable_q()).exclude(pk__in=excluded)
    rows = list(base.filter(prefilter).values_list(*fields)[:MAX_CANDIDATES])
    if len(rows) < MIN_POOL:
        rows += list(
            base.exclude(pk__in=[r[0] for r in rows])
            .order_by("-popularity")
            .values_list(*fields)[: MAX_CANDIDATES - len(rows)]
        )
    cached = VECTORS.get_many([r[0] for r in rows])
    rows = [r for r in rows if r[0] in cached]
    if not rows:
        return Pick(None, 0.0, 0, target)

    ids = np.fromiter((r[0] for r in rows), dtype=np.int64, count=len(rows))
    matrix = np.stack([cached[r[0]] for r in rows])
    scores = matrix @ target
    artists = np.array([r[1] for r in rows], dtype=object)
    pops = np.fromiter((r[2] for r in rows), dtype=np.float32, count=len(rows))
    if current is not None:
        scores -= 0.30 * (artists == current.artist)
    if last_artists:
        scores -= 0.15 * np.isin(artists, list(last_artists))
    if skipped:
        scores -= 0.20 * np.isin(ids, list(skipped))
    if asked["languages"]:
        langs = np.array([r[3] for r in rows], dtype=object)
        scores += REQUEST_BOOST["languages"] * np.isin(langs, asked["languages"])
    if asked["genres"]:
        genres = np.array([r[4] for r in rows], dtype=object)
        scores += REQUEST_BOOST["genres"] * np.isin(genres, asked["genres"])
    if asked["moods"]:
        hits = [sum(m in (r[5] or "") for m in asked["moods"]) for r in rows]
        scores += REQUEST_BOOST["moods"] * np.minimum(np.asarray(hits, dtype=np.float32), 2)
    if pops.max() > 0:
        scores += 0.05 * (np.log1p(pops) / np.log1p(pops.max()))
    seed = rng_seed if rng_seed is not None else hash((room.pk, room.state_version)) & 0xFFFFFFFF
    scores += np.random.default_rng(random.Random(seed).getrandbits(32)).uniform(0, 0.01, len(rows))

    best = int(np.argmax(scores))
    return Pick(Track.objects.get(pk=int(ids[best])), float(scores[best]), len(rows), target)
