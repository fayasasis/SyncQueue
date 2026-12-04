import time

from django.core.management.base import BaseCommand

from apps.catalog.hydrator import hydrate
from apps.catalog.models import Track
from apps.catalog.search.lexicon import GENRES, LANGUAGES, MOODS
from apps.catalog.search.parser import parse
from apps.core.ratelimit import ITUNES, peek

EXTRA = [
    "lofi focus",
    "hindi 90s",
    "tamil kuthu",
    "malayalam melody",
    "night drive synthwave",
    "rainy day acoustic",
    "gym motivation",
    "party hits",
    "late night chill",
    "morning acoustic",
]


def seed_queries() -> list[str]:
    queries: list[str] = []
    for i, lang in enumerate(LANGUAGES):
        queries.append(f"{lang} {MOODS[i % len(MOODS)]}")
        queries.append(f"{lang} {GENRES[(i * 3) % len(GENRES)]}")
        queries.append(f"{lang} {MOODS[(i + 5) % len(MOODS)]}")
    return list(dict.fromkeys([*queries, *EXTRA]))


class Command(BaseCommand):
    help = "Hydrate a baseline catalog from enabled providers (offline; waits for rate buckets)."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true")
        parser.add_argument("--limit", type=int, default=None)

    def handle(self, *args, dry_run=False, limit=None, **options):
        queries = seed_queries()[:limit] if limit else seed_queries()
        if dry_run:
            for q in queries:
                self.stdout.write(q)
            self.stdout.write(f"{len(queries)} queries (dry run)")
            return
        before = Track.objects.count()
        rows = []
        for q in queries:
            while peek(ITUNES()) < 1:  # offline command: wait instead of skipping iTunes
                time.sleep(1)
            tracks, report = hydrate([q], parse(q))
            rows.append((q, len(tracks), report.elapsed_ms, report.degraded))
            self.stdout.write(
                f"{q:32} {len(tracks):>4} tracks {report.elapsed_ms:>8.0f} ms"
                + ("  (degraded)" if report.degraded else "")
            )
        total = Track.objects.count()
        self.stdout.write(
            self.style.SUCCESS(
                f"queries={len(rows)} new_tracks={total - before} total_tracks={total}"
            )
        )
