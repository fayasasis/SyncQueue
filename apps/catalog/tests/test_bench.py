"""Latency budgets (NFR-2, NFR-3). Run with ``pytest -m bench``."""

import statistics
import time

import pytest
from django.db import connection

from apps.catalog import suggest
from apps.catalog.search import cache
from apps.catalog.tests.factories import bulk_tracks

pytestmark = [pytest.mark.bench, pytest.mark.django_db(transaction=True)]


def p95(samples):
    return statistics.quantiles(samples, n=20)[18]


@pytest.fixture
def catalog_5k():
    tracks = bulk_tracks(5000)
    connection.close()
    return tracks


def _time(fn, n):
    samples = []
    for i in range(n):
        started = time.perf_counter()
        fn(i)
        samples.append((time.perf_counter() - started) * 1000)
    return samples


def test_suggest_p95_under_20ms(catalog_5k):
    queries = ["mal", "kadhal", "neon high", "ishq dil", "lofi", "arijit", "barsaat raat", "summ"]
    samples = _time(lambda i: suggest.suggest(queries[i % len(queries)]), 200)
    assert p95(samples) < 20, f"p95={p95(samples):.1f}ms"


def test_cache_hit_p95_under_10ms(catalog_5k):
    cache.put(
        "bench",
        parsed_json={},
        display_title="Bench",
        intent="ENTITY",
        layer="L2",
        track_ids=[t.pk for t in catalog_5k[:25]],
        sample_query="bench",
    )
    samples = _time(lambda i: cache.get("bench"), 200)
    assert p95(samples) < 10, f"p95={p95(samples):.1f}ms"


def test_explain_uses_indexes(catalog_5k):
    with connection.cursor() as cursor:
        cursor.execute("EXPLAIN SELECT id FROM catalog_track WHERE search_key LIKE 'mal%%' LIMIT 5")
        cols = [c[0] for c in cursor.description]
        row = dict(zip(cols, cursor.fetchone(), strict=True))
        assert row["type"] == "range" and "search_key" in row["key"]
        cursor.execute(
            "EXPLAIN SELECT id FROM catalog_track WHERE MATCH(title, artist, album, mood_tags) "
            "AGAINST ('+neon* +high*' IN BOOLEAN MODE) LIMIT 5"
        )
        row = dict(zip(cols, cursor.fetchone(), strict=True))
        assert row["type"] == "fulltext"
