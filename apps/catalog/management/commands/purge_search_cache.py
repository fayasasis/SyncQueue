from django.core.management.base import BaseCommand
from django.db.models import Exists, OuterRef

from apps.catalog.models import SearchCache
from apps.core.timeutils import now
from apps.queue_eng.models import RoomSharedCrate
from apps.rooms.models import Room


def purge() -> int:
    live_crate = RoomSharedCrate.objects.filter(search_cache=OuterRef("pk")).exclude(
        room__state=Room.State.ENDED
    )
    expired = SearchCache.objects.filter(expires_at__lt=now()).filter(~Exists(live_crate))
    # Materialize first: MySQL can't DELETE from a table referenced in its own subquery (1093).
    expired_ids = list(expired.values_list("pk", flat=True))
    # Crates in ENDED rooms PROTECT their cache rows, so drop those crate rows first.
    RoomSharedCrate.objects.filter(
        search_cache_id__in=expired_ids, room__state=Room.State.ENDED
    ).delete()
    _, per_model = SearchCache.objects.filter(pk__in=expired_ids).delete()
    return per_model.get(SearchCache._meta.label, 0)


class Command(BaseCommand):
    help = "Delete expired search cache rows not referenced by crates of live rooms."

    def handle(self, *args, **options):
        self.stdout.write(f"purged={purge()}")
