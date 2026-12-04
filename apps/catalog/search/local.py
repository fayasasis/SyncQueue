"""Layer 2: local-only catalog search (no network) — the floor every search falls back to."""

from collections.abc import Iterable

from django.db import connection
from django.db.models import Q

from apps.catalog.models import Track
from apps.catalog.search import lexicon as lx
from apps.catalog.search.parser import ParsedQuery
from apps.core.text import strip_punct

FT_MIN_TOKEN = 2
MAX_TERMS = 12


def ft_terms(text: str, *, prefix: bool = False, required: bool = False) -> str:
    """Sanitize free text into a MySQL BOOLEAN MODE expression (operators stripped)."""
    words = [w for w in strip_punct(text).split() if len(w) >= FT_MIN_TOKEN]
    marker = "+" if required else ""
    star = "*" if prefix else ""
    return " ".join(f"{marker}{w}{star}" for w in words[:MAX_TERMS])


def fulltext(terms: str, limit: int, extra_where: str = "", params: Iterable = ()) -> list:
    """Return ``[(track_id, score)]`` best-first for a sanitized boolean expression."""
    if not terms:
        return []
    sql = (
        "SELECT id, MATCH(title, artist, album, mood_tags) AGAINST (%s IN BOOLEAN MODE) AS score "
        "FROM catalog_track WHERE MATCH(title, artist, album, mood_tags) "
        f"AGAINST (%s IN BOOLEAN MODE) {extra_where} ORDER BY score DESC, popularity DESC LIMIT %s"
    )
    with connection.cursor() as cursor:
        cursor.execute(sql, [terms, terms, *params, int(limit)])
        return [(row[0], float(row[1])) for row in cursor.fetchall()]


def best_title_hits(text: str, limit: int = 3) -> list[tuple[str, str]]:
    ids = [tid for tid, _ in fulltext(ft_terms(text), limit)]
    rows = {
        pk: (title, artist)
        for pk, title, artist in Track.objects.filter(pk__in=ids).values_list(
            "pk", "title", "artist"
        )
    }
    return [rows[i] for i in ids if i in rows]


def artist_exists(token: str) -> bool:
    return Track.objects.filter(artist__istartswith=token).exists()


def _facet_filter(parsed: ParsedQuery, *, strict_language: bool = True) -> Q:
    q = Q()
    if parsed.languages and strict_language:
        q &= Q(language__in=parsed.languages)
    if parsed.year_from:
        q &= Q(release_year__gte=parsed.year_from, release_year__lte=parsed.year_to)
    return q


def _mood_genre_q(parsed: ParsedQuery) -> Q:
    q = Q()
    for mood in parsed.moods:
        q |= Q(mood_tags__contains=mood)
    if parsed.genres:
        q |= Q(genre__in=parsed.genres)
    return q


def _text_queries(parsed: ParsedQuery, extra_queries: Iterable[str]) -> list[str]:
    texts: list[str] = []
    if parsed.quoted:
        texts.append(parsed.quoted)
    if parsed.by_artist:
        texts.append(" ".join([*parsed.tokens, parsed.by_artist]))
    elif parsed.tokens:
        texts.append(" ".join(parsed.tokens))
    texts.extend(q for q in extra_queries if q)
    return texts


def query_catalog(parsed: ParsedQuery, extra_queries: Iterable[str] = ()) -> list[Track]:
    """Candidates ordered by text relevance, then popularity; up to ``limit × 2``."""
    want = parsed.limit * 2
    scores: dict[int, float] = {}
    for text in _text_queries(parsed, extra_queries):
        for tid, score in fulltext(ft_terms(text), want):
            scores[tid] = max(scores.get(tid, 0.0), score)

    if scores:
        base = Track.objects.filter(pk__in=scores)
        filtered = list(base.filter(_facet_filter(parsed)))
        tracks = filtered if len(filtered) >= min(5, len(scores)) else list(base)
        tracks.sort(key=lambda t: (-scores[t.pk], -t.popularity))
    else:
        tracks = []

    if len(tracks) < want and (parsed.has_facets or parsed.scenes):
        seen = {t.pk for t in tracks}
        facet_q = _facet_filter(parsed)
        mood_q = _mood_genre_q(parsed)
        qs = Track.objects.exclude(pk__in=seen)
        pool = list(qs.filter(facet_q & mood_q).order_by("-popularity")[: want - len(tracks)])
        if len(pool) < want - len(tracks) and mood_q:
            pool += list(
                qs.filter(facet_q)
                .exclude(pk__in=[t.pk for t in pool])
                .order_by("-popularity")[: want - len(tracks) - len(pool)]
            )
        tracks.extend(pool)
    return tracks[:want]


def _title_case(words: Iterable[str]) -> str:
    seen: list[str] = []
    for w in words:
        for part in w.split():
            if part.lower() not in (s.lower() for s in seen):
                seen.append(part)
    return " ".join(p if p[0].isupper() else p.capitalize() for p in seen)


def scene_expansion(parsed: ParsedQuery) -> tuple[str, list[str]]:
    """Layer-2 scene fallback: language-specific templates first, scenes interleaved."""
    lang = parsed.languages[0] if parsed.languages else ""
    per_scene: list[list[str]] = []
    for scene in parsed.scenes:
        cue = next((k for k, (tag, _) in lx.SCENES.items() if tag == scene), None)
        templates = lx.SCENES[cue][1] if cue else []
        specific = [t.replace("{lang}", lang) for t in templates if "{lang}" in t and lang]
        generic = [t for t in templates if "{lang}" not in t]
        per_scene.append(specific + generic)
    queries: list[str] = []
    for round_ in range(max((len(s) for s in per_scene), default=0)):
        for options in per_scene:
            if round_ < len(options):
                query = " ".join(options[round_].split())
                if query not in queries:
                    queries.append(query)
    for mood in parsed.moods[:2]:
        query = f"{lang} {mood}".strip()
        if query not in queries:
            queries.append(query)
    if not queries and parsed.tokens:
        queries.append(" ".join(parsed.tokens))
    return display_title(parsed), queries[:5]


def display_title(parsed: ParsedQuery) -> str:
    if parsed.quoted:
        return parsed.quoted.title()[:120]
    if parsed.by_artist:
        head = " ".join(parsed.tokens).title()
        return (f"{head} by {parsed.by_artist.title()}" if head else parsed.by_artist.title())[:120]
    words: list[str] = [lang.capitalize() for lang in parsed.languages[:2]]
    words += [lx.SCENE_TITLES.get(s, s.replace("_", " ")) for s in parsed.scenes[:2]]
    words += [m.capitalize() for m in parsed.moods[:2] if m not in parsed.scenes]
    words += [lx.GENRE_TITLES.get(g, g.capitalize()) for g in parsed.genres[:2]]
    if parsed.year_from:
        decade = parsed.year_to != parsed.year_from
        words.append(f"{str(parsed.year_from)[2:]}s" if decade else str(parsed.year_from))
    title = _title_case(words)
    if parsed.tokens:
        tail = " ".join(parsed.tokens).title()
        title = f"{title} · {tail}" if title else tail
    return (title or "Mixed Picks")[:120]
