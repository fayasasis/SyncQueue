from django.db.models import F

from apps.core.timeutils import now
from apps.rooms.models import Room, RoomEvent


def bump(room: Room) -> int:
    Room.objects.filter(pk=room.pk).update(
        state_version=F("state_version") + 1, last_activity_at=now()
    )
    room.refresh_from_db(fields=["state_version", "last_activity_at"])
    return room.state_version


def emit(room: Room, type_: str, actor=None, **payload) -> RoomEvent:
    return RoomEvent.objects.create(room=room, type=type_, actor=actor, payload=payload)
