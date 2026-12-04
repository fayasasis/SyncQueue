"""Print EXPLAIN plans for the hot queries as Markdown (used to refresh docs/perf.md).

Usage: python scripts/explain_queries.py  (against a migrated DB with some catalog data)
"""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "syncqueue.settings.dev")

import django  # noqa: E402

django.setup()

from django.db import connection  # noqa: E402
from django.db.models import Q  # noqa: E402

from apps.catalog.models import Track  # noqa: E402
from apps.queue_eng.services.ranking import ranked_queue  # noqa: E402
from apps.rooms.models import Room, RoomMembership  # noqa: E402
from apps.rooms.services.membership import active_cutoff  # noqa: E402

COLUMNS = ("table", "type", "possible_keys", "key", "rows", "Extra")


def explain(label: str, sql: str, params) -> None:
    with connection.cursor() as cursor:
        cursor.execute("EXPLAIN " + sql, params)
        names = [c[0] for c in cursor.description]
        rows = [dict(zip(names, r, strict=True)) for r in cursor.fetchall()]
    print(f"\n### {label}\n")
    print("| " + " | ".join(COLUMNS) + " |")
    print("|" + "---|" * len(COLUMNS))
    for row in rows:
        print("| " + " | ".join(str(row.get(c) or "") for c in COLUMNS) + " |")


def qs_sql(qs):
    return qs.query.sql_with_params()


room_id = Room.objects.values_list("pk", flat=True).first() or 1
explain("Queue ranking (`ranked_queue`)", *qs_sql(ranked_queue(room_id)))
explain(
    "Active listener count",
    *qs_sql(
        RoomMembership.objects.filter(
            room_id=room_id, left_at__isnull=True, last_seen_at__gte=active_cutoff()
        ).values("pk")
    ),
)
explain(
    "Suggest: single-token prefix",
    "SELECT id FROM catalog_track WHERE search_key LIKE %s LIMIT 5",
    ["mal%"],
)
explain(
    "Suggest / Layer 2: FULLTEXT boolean",
    "SELECT id FROM catalog_track WHERE MATCH(title, artist, album, mood_tags) "
    "AGAINST (%s IN BOOLEAN MODE) LIMIT 5",
    ["+late* +night*"],
)
explain(
    "Auto-DJ prefilter",
    *qs_sql(
        Track.objects.filter(stream_url__isnull=False)
        .filter(Q(language__in=["malayalam"]) | Q(energy_score__range=(0.2, 0.7)))
        .values_list("pk", "artist", "popularity")[:2000]
    ),
)
explain(
    "Lobby (public rooms)",
    *qs_sql(
        Room.objects.filter(is_public=True)
        .exclude(state="ENDED")
        .order_by("-last_activity_at")[:50]
    ),
)
