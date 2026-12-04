"""Quorum vote-skip (FR-4.4, §7.7)."""

import math

from django.db import connection

from apps.rooms.models import Room
from apps.rooms.services.membership import active_cutoff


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
