"""Smart search orchestration: L1 cache → L2 parse/local → L3 LLM scene → L4 hydration."""

import logging
import time
from dataclasses import dataclass, field

from apps.catalog.hydrator import hydrate
from apps.catalog.models import SearchCache, Track
from apps.catalog.search import cache, llm, local, ranking
from apps.catalog.search.intent import ENTITY, EXACT, SCENE, classify
from apps.catalog.search.normalize import canonical_key
from apps.catalog.search.parser import ParsedQuery, parse

log = logging.getLogger(__name__)
UPSTREAM_DEGRADED = "UPSTREAM_DEGRADED"


@dataclass
class SearchResult:
    search_cache: SearchCache | None
    tracks: list[Track]
    parsed: ParsedQuery
    intent: str
    layer: str
    cached: bool
    llm_fallback: str | None = None
    warnings: list[str] = field(default_factory=list)
    timing_ms: dict[str, float] = field(default_factory=dict)
    crate_id: int | None = None


@dataclass
class Plan:
    title: str
    queries: list[str]
    targets: ranking.Targets
    layer: str = "L2"
    llm_fallback: str | None = None


def _entity_queries(p: ParsedQuery) -> list[str]:
    queries: list[str] = []
    tokens = " ".join(p.tokens)
    lang = p.languages[0] if p.languages else ""
    facet = " ".join(x for x in (lang, *(p.moods[:1]), *(p.genres[:1])) if x)
    year = str(p.year_from) if p.year_from and p.year_from == p.year_to else ""
    for q in (
        " ".join(x for x in (tokens, facet, year) if x),
        " ".join(x for x in (tokens, lang) if x),
        " ".join(x for x in (facet, year) if x),
        tokens,
        " ".join(x for x in (lang, *(p.genres[:1])) if x),
    ):
        q = " ".join(q.split())
        if q and q not in queries:
            queries.append(q)
    return queries[:5] or [p.display or p.raw]


def build_plan(p: ParsedQuery, intent: str) -> Plan:
    if intent == EXACT:
        q = p.quoted or " ".join([*p.tokens, *([p.by_artist] if p.by_artist else [])])
        queries = [q] if q else [p.display]
        if p.by_artist and p.tokens:
            queries.append(p.by_artist)
        targets = ranking.Targets(moods=p.moods, queries=tuple(queries))
        return Plan(local.display_title(p), queries, targets)

    if intent == ENTITY:
        queries = _entity_queries(p)
        return Plan(
            local.display_title(p), queries, ranking.Targets(p.moods, queries=tuple(queries))
        )

    translation, reason = llm.translate_scene(p)
    if translation is not None:
        moods = tuple(dict.fromkeys([*translation.mood_tags, *p.moods]))
        return Plan(
            translation.playlist_title,
            list(translation.queries),
            ranking.Targets(
                moods, translation.target_bpm, translation.energy, tuple(translation.queries)
            ),
            layer="L3",
            llm_fallback=None,
        )
    title, queries = local.scene_expansion(p)
    return Plan(
        title, queries, ranking.Targets(p.moods, queries=tuple(queries)), llm_fallback=reason
    )


def _mark(timing, name: str, started: float, sink: dict) -> float:
    elapsed = (time.perf_counter() - started) * 1000
    sink[name] = round(elapsed, 1)
    if timing is not None:
        timing.add(name, elapsed)
    return time.perf_counter()


def run(raw: str, timing=None) -> SearchResult:
    """Never raises upstream errors; empty results come back with ``UPSTREAM_DEGRADED``."""
    marks: dict[str, float] = {}
    t = time.perf_counter()
    parsed = parse(raw)
    key = canonical_key(parsed)
    t = _mark(timing, "parse", t, marks)

    hit = cache.get(key)
    if hit is not None:
        _mark(timing, "cache", t, marks)
        return SearchResult(
            hit.cache,
            hit.tracks,
            parsed,
            hit.cache.intent_type,
            hit.cache.layer_used,
            cached=True,
            timing_ms=marks,
        )

    intent = classify(parsed)
    plan = build_plan(parsed, intent)
    t = _mark(timing, "llm", t, marks)

    candidates = local.query_catalog(parsed, plan.queries)
    t = _mark(timing, "db", t, marks)

    warnings: list[str] = []
    origin: dict[int, str] = {}
    if len(candidates) < parsed.limit or intent != EXACT:
        hydrated, report = hydrate(plan.queries, parsed)
        candidates += hydrated
        origin = report.origin
        if report.degraded:
            warnings.append(UPSTREAM_DEGRADED)
        t = _mark(timing, "hydrate", t, marks)

    plan.targets.origin = origin
    ranked = ranking.rank(candidates, parsed, plan.targets, intent)
    if not ranked and UPSTREAM_DEGRADED not in warnings:
        warnings.append(UPSTREAM_DEGRADED)

    if not ranked:  # never cache an empty (likely degraded) result
        _mark(timing, "rank", t, marks)
        return SearchResult(
            None,
            [],
            parsed,
            intent,
            plan.layer,
            cached=False,
            llm_fallback=plan.llm_fallback,
            warnings=warnings,
            timing_ms=marks,
        )

    sc = cache.put(
        key,
        parsed_json={
            **parsed.as_json(),
            "queries": plan.queries,
            "llm_fallback": plan.llm_fallback,
        },
        display_title=plan.title,
        intent=intent,
        layer=plan.layer if intent == SCENE else "L2",
        track_ids=[tr.pk for tr in ranked],
        sample_query=raw,
    )
    _mark(timing, "rank", t, marks)
    log.info(
        "search",
        extra={
            "intent": intent,
            "layer": sc.layer_used,
            "cache_hit": False,
            "llm_fallback": plan.llm_fallback,
            "tracks": len(ranked),
        },
    )
    return SearchResult(
        sc,
        ranked,
        parsed,
        intent,
        sc.layer_used,
        cached=False,
        llm_fallback=plan.llm_fallback,
        warnings=warnings,
        timing_ms=marks,
    )
