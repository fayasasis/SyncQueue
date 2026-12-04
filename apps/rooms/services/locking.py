"""Room mutation toolkit.

LOCK ORDER: Room → QueueItem → votes. Every mutating room service must be
``@retry_on_deadlock`` + ``transaction.atomic()`` + ``lock_room()`` first + ``bump()``
before commit, so ``state_version`` changes exactly when observable state changes.

INVARIANT: every ``emit()`` happens in a transaction that also calls ``bump()``. The state
endpoint relies on this to skip the events query when the client's version is current.
"""

from apps.core.exceptions import RoomEnded
from apps.rooms.models import Room


def lock_room(room_id: int, *, allow_ended: bool = False) -> Room:
    room = Room.objects.select_for_update().get(pk=room_id)
    if room.state == Room.State.ENDED and not allow_ended:
        raise RoomEnded()
    return room
