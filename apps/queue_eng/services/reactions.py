"""Live reactions on the playing track: a burst for everyone, a signal for Auto-DJ and recap."""

from django.db import IntegrityError, transaction

from apps.core.db import retry_on_deadlock
from apps.core.exceptions import StaleTrack
from apps.queue_eng.models import QueueItem, Reaction
from apps.rooms.models import Room, RoomEvent
from apps.rooms.services.events import bump, emit
from apps.rooms.services.locking import lock_room
from apps.rooms.services.membership import get_membership

REACTABLE = (Room.State.PLAYING, Room.State.PAUSED)


@retry_on_deadlock
def react(room: Room, user, queue_item_id: int, emoji: str) -> dict:
    """Every tap is broadcast; only a user's first tap per emoji counts toward the totals."""
    with transaction.atomic():
        locked = lock_room(room.pk)
        get_membership(locked, user)
        if locked.state not in REACTABLE or locked.current_queue_item_id != queue_item_id:
            raise StaleTrack()
        item = QueueItem.objects.select_for_update().select_related("track").get(pk=queue_item_id)
        counted = False
        try:
            with transaction.atomic():
                Reaction.objects.create(queue_item=item, user=user, emoji=emoji)
            counted = True
        except IntegrityError:
            pass
        if counted:
            counts = dict(item.reaction_counts or {})
            counts[emoji] = counts.get(emoji, 0) + 1
            item.reaction_counts = counts
            item.save(update_fields=["reaction_counts"])
        emit(locked, RoomEvent.Type.REACTION, actor=user, emoji=emoji, queue_item_id=item.pk)
        bump(locked)
        return {"queue_item_id": item.pk, "counts": item.reaction_counts, "counted": counted}


def total(counts: dict | None) -> int:
    return sum((counts or {}).values())
