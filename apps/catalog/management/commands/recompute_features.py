from django.core.management.base import BaseCommand

from apps.catalog import features
from apps.catalog.models import Track


class Command(BaseCommand):
    help = "Rebuild bpm/energy/moods/feature_vec for every track (lexicon or weight changes)."

    def add_arguments(self, parser):
        parser.add_argument("--batch", type=int, default=500)
        parser.add_argument(
            "--llm",
            action="store_true",
            help="Reserved: LLM enrichment of HEURISTIC tracks when the llm bucket allows.",
        )

    def handle(self, *args, batch=500, llm=False, **options):
        if llm:
            self.stdout.write("LLM enrichment is not enabled in v1; running heuristic rebuild.")
        fields = [
            "bpm",
            "energy_score",
            "mood_tags",
            "genre",
            "language",
            "feature_source",
            "feature_vec",
        ]
        updated = 0
        last_id = 0
        while True:
            rows = list(Track.objects.filter(pk__gt=last_id).order_by("pk")[:batch])
            if not rows:
                break
            for track in rows:
                features.apply(track)
            Track.objects.bulk_update(rows, fields, batch_size=batch)
            updated += len(rows)
            last_id = rows[-1].pk
        from apps.ai_dj.recommender import VECTORS

        VECTORS.clear()  # this process; web workers refresh within VectorCache.TTL_S
        self.stdout.write(f"recomputed={updated}")
