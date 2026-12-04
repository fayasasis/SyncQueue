"""Quorum vote-skip (FR-4.4, §7.7)."""

import math

from django.db import IntegrityError, connection, transaction

from apps.core.db import retry_on_deadlock
from apps.core.exceptions import StaleTrack
from apps.queue_eng.models import SkipVote
from apps.rooms.models import Room, RoomEvent
from apps.rooms.services.events import bump, emit
from apps.rooms.services.locking import lock_room
from apps.rooms.services.membership import active_cutoff, get_membership, touch


def needed(active: int, pct: int) -> int:
    return max(1, math.ceil(active * pct / 100))


def _voters_and_active(room: Room) -> tuple[list[int], int]:
    """One round-trip: active listener count plus skip voters for the current item."""
    item_id = room.current_queue_item_id if room.state == Room.State.PLAYING else None
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT (SELECT COUNT(*) FROM rooms_roommembership WHERE room_id = %s "
            "AND left_at IS NULL AND last_seen_at >= %s), "
            "(SELECT GROUP_CONCAT(user_id) FROM queue_eng_skipvote WHERE queue_item_id = %s)",
            [room.pk, active_cutoff(), item_id or 0],
        )
        active, voters = cursor.fetchone()
    return ([int(v) for v in voters.split(",")] if voters else []), int(active)


def skip_status(room: Room, user=None) -> dict:
    voters, active = _voters_and_active(room)
    return {
        "queue_item_id": room.current_queue_item_id,
        "votes": len(voters),
        "needed": needed(active, room.skip_threshold_pct),
        "pct": room.skip_threshold_pct,
        "active_listeners": active,
        "i_voted": bool(user is not None and user.pk in voters),
    }


def quorum_met(status: dict) -> bool:
    return status["votes"] > 0 and status["votes"] >= status["needed"]


def maybe_skip_quorum_lazily(room: Room, status: dict | None = None) -> bool:
    """Listeners may have left since votes were cast, so the quorum can now be met."""
    if room.state != Room.State.PLAYING or not room.current_queue_item_id:
        return False
    status = status or skip_status(room)
    if quorum_met(status):
        from apps.rooms.services.advance import advance

        return advance(room.pk, room.current_queue_item_id, "VOTE_SKIP")
    return False


@retry_on_deadlock
def _cast(room_id: int, user, queue_item_id: int) -> dict:
    with transaction.atomic():
        room = lock_room(room_id)
        touch(get_membership(room, user))  # the voter counts as an active listener
        if room.state != Room.State.PLAYING or room.current_queue_item_id != queue_item_id:
            raise StaleTrack()
        try:
            with transaction.atomic():  # savepoint: duplicate votes are idempotent
                SkipVote.objects.create(queue_item_id=queue_item_id, user=user)
                emit(room, RoomEvent.Type.SKIP_VOTED, actor=user, queue_item_id=queue_item_id)
        except IntegrityError:
            pass
        status = skip_status(room, user)
        bump(room)
        return status


def cast(room: Room, user, queue_item_id: int) -> dict:
    from apps.rooms.services.advance import advance

    status = _cast(room.pk, user, queue_item_id)
    advanced = quorum_met(status) and advance(room.pk, queue_item_id, "VOTE_SKIP")
    return {**status, "advanced": bool(advanced)}


@retry_on_deadlock
def retract(room: Room, user, queue_item_id: int) -> dict:
    with transaction.atomic():
        locked = lock_room(room.pk)
        get_membership(locked, user)
        if locked.state != Room.State.PLAYING or locked.current_queue_item_id != queue_item_id:
            raise StaleTrack()
        deleted, _ = SkipVote.objects.filter(queue_item_id=queue_item_id, user=user).delete()
        if deleted:
            bump(locked)
        return {**skip_status(locked, user), "advanced": False}
