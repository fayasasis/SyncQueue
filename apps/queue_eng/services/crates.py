from django.db import transaction

from apps.catalog.models import SearchCache
from apps.core.db import retry_on_deadlock
from apps.core.timeutils import now
from apps.queue_eng.models import RoomSharedCrate
from apps.rooms.models import Room, RoomEvent
from apps.rooms.services.events import bump, emit
from apps.rooms.services.locking import lock_room


@retry_on_deadlock
def publish(room: Room, user, sc: SearchCache, query: str, track_count: int) -> RoomSharedCrate:
    with transaction.atomic():
        locked = lock_room(room.pk)
        t = now()
        crate, created = RoomSharedCrate.objects.get_or_create(
            room=locked,
            search_cache=sc,
            defaults={
                "shared_by": user,
                "title": sc.display_title[:120],
                "track_count": track_count,
                "last_shared_at": t,
            },
        )
        if not created:
            crate.title = sc.display_title[:120]
            crate.track_count = track_count
            crate.last_shared_at = t
            crate.save(update_fields=["title", "track_count", "last_shared_at"])
        emit(
            locked,
            RoomEvent.Type.SEARCHED,
            actor=user,
            query=query[:200],
            title=crate.title,
            track_count=track_count,
            crate_id=crate.pk,
        )
        bump(locked)
        return crate


@retry_on_deadlock
def delete(room: Room, crate_id: int) -> bool:
    with transaction.atomic():
        locked = lock_room(room.pk)
        deleted, _ = RoomSharedCrate.objects.filter(room=locked, pk=crate_id).delete()
        if deleted:
            bump(locked)
        return bool(deleted)
