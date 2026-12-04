"""Layer 4: parallel provider hydration with a hard deadline, dedupe and idempotent persist."""

import logging
import time
from concurrent.futures import ThreadPoolExecutor, wait
from dataclasses import dataclass, field

from django.db import connection
from django.db.models import Q

from apps.catalog import features
from apps.catalog.models import Track
from apps.catalog.providers.base import TrackDTO, enabled_providers
from apps.catalog.text import dedupe_key, search_key
from apps.core.ratelimit import ITUNES, try_acquire

log = logging.getLogger(__name__)

MAX_QUERIES = 5
DEADLINE_S = 5.0
EXECUTOR = ThreadPoolExecutor(max_workers=10, thread_name_prefix="hydrate")


@dataclass
class HydrationReport:
    calls: int = 0
    failures: list[str] = field(default_factory=list)
    timeouts: int = 0
    skipped: list[str] = field(default_factory=list)
    latency_ms: dict[str, float] = field(default_factory=dict)
    elapsed_ms: float = 0.0
    origin: dict[int, str] = field(default_factory=dict)  # track id → originating query

    @property
    def degraded(self) -> bool:
        return bool(self.failures or self.timeouts)


def _run(provider, query: str) -> tuple[list[TrackDTO], float]:
    started = time.perf_counter()
    try:
        return provider.search(query), (time.perf_counter() - started) * 1000
    finally:
        connection.close()  # worker threads must never leak DB connections


def _better(a: TrackDTO, b: TrackDTO) -> TrackDTO:
    """Prefer a full stream, then artwork, then popularity."""
    rank_a = (bool(a.stream_url), bool(a.artwork_url), a.popularity)
    rank_b = (bool(b.stream_url), bool(b.artwork_url), b.popularity)
    return a if rank_a >= rank_b else b


def dedupe(dtos: list[TrackDTO]) -> list[TrackDTO]:
    by_ext: dict[tuple[str, str], TrackDTO] = {}
    for dto in dtos:
        by_ext.setdefault((dto.source, dto.external_id), dto)
    by_key: dict[str, TrackDTO] = {}
    for dto in by_ext.values():
        key = dedupe_key(dto.title, dto.artist)
        by_key[key] = _better(by_key[key], dto) if key in by_key else dto
    return list(by_key.values())


def to_track(dto: TrackDTO, parsed=None) -> Track:
    f = features.estimate(
        dto.title,
        dto.album,
        dto.genre,
        dto.provider_moods,
        dto.provider_bpm,
        None,
        parsed,
    )
    return Track(
        source=dto.source,
        external_id=dto.external_id,
        title=dto.title,
        artist=dto.artist,
        album=dto.album,
        genre=(f.genre or dto.genre)[:64],
        language=f.language,
        release_year=dto.release_year,
        explicit=dto.explicit,
        artwork_url=dto.artwork_url,
        preview_url=dto.preview_url,
        stream_url=dto.stream_url,
        duration_ms=dto.duration_ms,
        bpm=f.bpm,
        energy_score=f.energy,
        mood_tags=",".join(f.moods),
        feature_source=f.source,
        feature_vec=f.vector,
        popularity=dto.popularity,
        search_key=search_key(dto.title, dto.artist),
        dedupe_key=dedupe_key(dto.title, dto.artist),
    )


def persist(dtos: list[TrackDTO], parsed=None) -> list[Track]:
    if not dtos:
        return []
    Track.objects.bulk_create(
        [to_track(d, parsed) for d in dtos], ignore_conflicts=True, batch_size=200
    )
    # MySQL returns no primary keys with ignore_conflicts → re-select, preserving DTO order.
    by_source: dict[str, list[str]] = {}
    for d in dtos:
        by_source.setdefault(d.source, []).append(d.external_id)
    q = Q()
    for source, ids in by_source.items():
        q |= Q(source=source, external_id__in=ids)
    rows = {(t.source, t.external_id): t for t in Track.objects.filter(q)}
    return [rows[(d.source, d.external_id)] for d in dtos if (d.source, d.external_id) in rows]


def hydrate(
    queries: list[str], parsed=None, deadline_s: float = DEADLINE_S
) -> tuple[list[Track], HydrationReport]:
    report = HydrationReport()
    started = time.perf_counter()
    tasks = {}
    for query in [q for q in dict.fromkeys(queries) if q][:MAX_QUERIES]:
        for provider in enabled_providers():
            # Shared quota is acquired on the request thread (DB access stays off workers).
            if provider.SOURCE == "ITUNES" and not try_acquire(ITUNES()):
                report.skipped.append(f"{provider.NAME}:rate_limited")
                continue
            tasks[EXECUTOR.submit(_run, provider, query)] = (provider.NAME, query)
    report.calls = len(tasks)

    dtos: list[TrackDTO] = []
    done, not_done = wait(tasks, timeout=deadline_s)
    for future in done:
        name, query = tasks[future]
        try:
            results, latency = future.result()
        except Exception as exc:  # adapters should not raise; this is a safety net
            report.failures.append(f"{name}:{type(exc).__name__}")
            continue
        report.latency_ms[f"{name}:{query}"] = round(latency, 1)
        for result in results:
            result.query = result.query or query
        dtos.extend(results)
    for future in not_done:
        future.cancel()  # running threads finish on their own per-call timeouts
        report.timeouts += 1

    tracks = persist(dedupe(dtos), parsed)
    origin_by_ext = {(d.source, d.external_id): d.query for d in dtos}
    report.origin = {t.pk: origin_by_ext.get((t.source, t.external_id), "") for t in tracks}
    report.elapsed_ms = round((time.perf_counter() - started) * 1000, 1)
    log.info(
        "hydrate",
        extra={
            "calls": report.calls,
            "tracks": len(tracks),
            "timeouts": report.timeouts,
            "failures": report.failures,
            "elapsed_ms": report.elapsed_ms,
        },
    )
    return tracks, report
