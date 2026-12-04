"""Host playback controls with exact clock math (§6.2 invariants, FR-3.1)."""

from datetime import timedelta

from django.db import transaction
from rest_framework.exceptions import ValidationError

from apps.core.db import retry_on_deadlock
from apps.core.exceptions import StaleTrack
from apps.core.timeutils import ms_between, now
from apps.queue_eng.models import QueueItem
from apps.rooms.models import Room, RoomEvent
from apps.rooms.services.advance import DEFAULT_DURATION_MS, advance
from apps.rooms.services.events import bump, emit
from apps.rooms.services.locking import lock_room

ACTIONS = ("play", "pause", "seek", "skip")


def _duration(room: Room) -> int:
    item = room.current_queue_item
    return (item.playback_duration_ms if item else None) or DEFAULT_DURATION_MS


@retry_on_deadlock
def _mutate(room_id: int, actor, action: str, position_ms: int | None) -> str | None:
    """Returns ``"advance"`` when the caller must start playback from IDLE."""
    with transaction.atomic():
        room = lock_room(room_id)
        t = now()
        if action == "play":
            if room.state == Room.State.IDLE:
                return "advance"
            if room.state == Room.State.PAUSED:
                room.track_started_at = t - timedelta(milliseconds=room.paused_offset_ms)
                room.state = Room.State.PLAYING
            else:
                return None
        elif action == "pause":
            if room.state != Room.State.PLAYING:
                return None
            elapsed = ms_between(room.track_started_at, t)
            room.paused_offset_ms = max(0, min(elapsed, _duration(room)))
            room.state = Room.State.PAUSED
        elif action == "seek":
            if room.state not in (Room.State.PLAYING, Room.State.PAUSED):
                raise ValidationError({"action": ["Nothing is playing."]})
            if position_ms is None:
                raise ValidationError({"position_ms": ["Required for seek."]})
            position = max(0, min(position_ms, max(_duration(room) - 1000, 0)))
            if room.state == Room.State.PLAYING:
                room.track_started_at = t - timedelta(milliseconds=position)
            else:
                room.paused_offset_ms = position
        room.save(update_fields=["state", "track_started_at", "paused_offset_ms"])
        emit(room, RoomEvent.Type.PLAYBACK, actor=actor, action=action, position_ms=position_ms)
        bump(room)
        return None


def control(room: Room, actor, action: str, *, position_ms=None, queue_item_id=None) -> bool:
    if action not in ACTIONS:
        raise ValidationError({"action": [f"Must be one of {', '.join(ACTIONS)}."]})
    if action == "skip":
        if not queue_item_id or queue_item_id != room.current_queue_item_id:
            raise StaleTrack()
        if not advance(room.pk, queue_item_id, QueueItem.EndReason.HOST_SKIP):
            raise StaleTrack()
        return True
    if _mutate(room.pk, actor, action, position_ms) == "advance":
        return advance(room.pk, None, QueueItem.EndReason.COMPLETED)
    return True
