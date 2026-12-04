from django.db import transaction

from apps.core.db import retry_on_deadlock
from apps.core.exceptions import ForbiddenRole, PinLimit, StaleTrack
from apps.queue_eng.models import QueueItem
from apps.rooms.models import RoomEvent, RoomMembership
from apps.rooms.services.advance import advance, after_change
from apps.rooms.services.events import bump, emit
from apps.rooms.services.locking import lock_room
from apps.rooms.services.membership import get_membership

MAX_PINNED = 3
MODERATORS = (RoomMembership.Role.HOST, RoomMembership.Role.CO_DJ)


def _locked_item(item_id: int, user, *, moderator: bool):
    room_id = QueueItem.objects.values_list("room_id", flat=True).get(pk=item_id)
    room = lock_room(room_id)
    membership = get_membership(room, user)
    if moderator and membership.role not in MODERATORS:
        raise ForbiddenRole()
    item = QueueItem.objects.select_for_update().select_related("track").get(pk=item_id)
    return room, membership, item


@retry_on_deadlock
def set_pinned(item_id: int, user, pinned: bool) -> QueueItem:
    with transaction.atomic():
        room, _, item = _locked_item(item_id, user, moderator=True)
        if item.status != QueueItem.Status.QUEUED:
            raise StaleTrack()
        if item.is_pinned == pinned:
            return item
        if pinned:
            count = QueueItem.objects.filter(
                room=room, status=QueueItem.Status.QUEUED, is_pinned=True
            ).count()
            if count >= MAX_PINNED:
                raise PinLimit()
        item.is_pinned = pinned
        item.save(update_fields=["is_pinned"])
        if pinned:
            emit(room, RoomEvent.Type.PINNED, actor=user, title=item.track.title)
        bump(room)
        return item


@retry_on_deadlock
def _remove(item_id: int, user) -> tuple[int, int | None]:
    with transaction.atomic():
        room, membership, item = _locked_item(item_id, user, moderator=False)
        is_owner = item.added_by_id == user.pk
        if membership.role not in MODERATORS and not (
            is_owner and item.status == QueueItem.Status.QUEUED
        ):
            raise ForbiddenRole()
        if item.status == QueueItem.Status.PLAYING:
            return room.pk, item.pk  # handled as a force skip after this transaction
        if item.status != QueueItem.Status.QUEUED:
            raise StaleTrack()
        item.status = QueueItem.Status.REMOVED
        item.end_reason = QueueItem.EndReason.REMOVED
        item.save(update_fields=["status", "end_reason"])
        emit(room, RoomEvent.Type.REMOVED, actor=user, title=item.track.title)
        bump(room)
        return room.pk, None


def remove(item_id: int, user) -> None:
    room_id, playing_id = _remove(item_id, user)
    if playing_id is not None:
        advance(room_id, playing_id, QueueItem.EndReason.REMOVED)
    else:
        after_change(room_id)
