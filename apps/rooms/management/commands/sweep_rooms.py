from datetime import timedelta

from django.core.management.base import BaseCommand
from django.db.models import Exists, OuterRef

from apps.ai_dj.models import SessionRecap
from apps.catalog.search.cache import flush_hits
from apps.core.timeutils import now
from apps.rooms.models import Room, RoomEvent, RoomMembership
from apps.rooms.services import host_transfer, lifecycle

ABANDONED_AFTER = timedelta(minutes=30)
EVENT_RETENTION = timedelta(days=7)


def sweep() -> dict:
    t = now()
    recently_active = RoomMembership.objects.filter(
        room=OuterRef("pk"), left_at__isnull=True, last_seen_at__gte=t - ABANDONED_AFTER
    )
    live = Room.objects.exclude(state=Room.State.ENDED)
    abandoned = list(live.filter(~Exists(recently_active), created_at__lt=t - ABANDONED_AFTER))
    for room in abandoned:
        lifecycle.end_room(room, actor=None)

    transfers = 0
    for room in live.filter(Exists(recently_active)):
        if host_transfer.maybe_transfer(room):
            transfers += 1

    finalized = SessionRecap.objects.filter(is_final=True).values("room_id")
    old_events = RoomEvent.objects.filter(
        room__state=Room.State.ENDED,
        room__ended_at__lt=t - EVENT_RETENTION,
        room_id__in=finalized,
        created_at__lt=t - EVENT_RETENTION,
    )
    deleted, _ = old_events.delete()
    flushed = flush_hits()
    return {
        "ended": len(abandoned),
        "host_transfers": transfers,
        "events_deleted": deleted,
        "hits_flushed": flushed,
    }


class Command(BaseCommand):
    help = "End abandoned rooms, hand off idle hosts, trim old events (run every 5 min)."

    def handle(self, *args, **options):
        self.stdout.write(" ".join(f"{k}={v}" for k, v in sweep().items()))
