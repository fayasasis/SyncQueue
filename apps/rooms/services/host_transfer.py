"""Host hand-off when the host goes quiet (§7.1)."""

from datetime import timedelta

from django.db import transaction

from apps.core.db import retry_on_deadlock
from apps.core.timeutils import now
from apps.rooms.models import Room, RoomEvent, RoomMembership
from apps.rooms.services.events import bump, emit
from apps.rooms.services.locking import lock_room
from apps.rooms.services.membership import active_cutoff

HOST_IDLE = timedelta(minutes=10)


def host_is_idle(room: Room, host_last_seen) -> bool:
    return host_last_seen is None or host_last_seen < now() - HOST_IDLE


@retry_on_deadlock
def maybe_transfer(room: Room) -> RoomMembership | None:
    with transaction.atomic():
        locked = lock_room(room.pk)
        host = RoomMembership.objects.filter(room=locked, role=RoomMembership.Role.HOST).first()
        host_seen = host.last_seen_at if host and host.left_at is None else None
        if not host_is_idle(locked, host_seen):
            return None
        active = (
            RoomMembership.objects.filter(
                room=locked, left_at__isnull=True, last_seen_at__gte=active_cutoff()
            )
            .exclude(role=RoomMembership.Role.HOST)
            .select_related("user")
        )
        successor = (
            active.filter(role=RoomMembership.Role.CO_DJ).order_by("joined_at", "pk").first()
            or active.order_by("-total_present_ms", "joined_at", "pk").first()
        )
        if successor is None:
            return None
        if host is not None:
            host.role = RoomMembership.Role.CO_DJ
            host.save(update_fields=["role"])
        successor.role = RoomMembership.Role.HOST
        successor.save(update_fields=["role"])
        locked.host_id = successor.user_id
        locked.save(update_fields=["host"])
        emit(
            locked,
            RoomEvent.Type.ROLE_CHANGED,
            user_id=successor.user_id,
            display_name=successor.user.display_name,
            role=RoomMembership.Role.HOST,
            reason="host_inactive",
        )
        bump(locked)
        return successor
