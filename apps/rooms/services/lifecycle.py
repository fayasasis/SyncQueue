from django.db import IntegrityError, transaction
from rest_framework.exceptions import ValidationError

from apps.core.db import retry_on_deadlock
from apps.core.exceptions import DomainError
from apps.core.timeutils import now
from apps.rooms.models import Room, RoomEvent, RoomMembership
from apps.rooms.services import codes
from apps.rooms.services.events import bump, emit
from apps.rooms.services.locking import lock_room

SETTINGS_FIELDS = (
    "name",
    "is_public",
    "skip_threshold_pct",
    "max_tracks_per_user",
    "auto_dj_enabled",
    "autoplay_on_first_add",
    "timezone",
)


def create_room(host, **fields) -> Room:
    for attempt in range(2):
        try:
            with transaction.atomic():
                t = now()
                room = Room.objects.create(code=codes.allocate(), host=host, **fields)
                RoomMembership.objects.create(
                    room=room, user=host, role=RoomMembership.Role.HOST, last_seen_at=t
                )
                emit(room, RoomEvent.Type.JOINED, actor=host, rejoin=False)
                bump(room)
                return room
        except IntegrityError:
            if attempt:
                raise
    raise RuntimeError("unreachable")  # pragma: no cover


def update_settings(room: Room, actor, changes: dict) -> Room:
    locked = _update_settings(room, actor, changes)
    if changes.get("auto_dj_enabled"):
        from apps.rooms.services.advance import after_change

        after_change(room.pk)
    return locked


@retry_on_deadlock
def _update_settings(room: Room, actor, changes: dict) -> Room:
    with transaction.atomic():
        locked = lock_room(room.pk)
        applied = {}
        for field, value in changes.items():
            if field in SETTINGS_FIELDS and getattr(locked, field) != value:
                setattr(locked, field, value)
                applied[field] = value
        if applied:
            locked.save(update_fields=list(applied))
            emit(locked, RoomEvent.Type.SETTINGS_CHANGED, actor=actor, changes=applied)
            bump(locked)
        return locked


@retry_on_deadlock
def change_role(room: Room, actor, target_user_id: int, role: str) -> RoomMembership:
    with transaction.atomic():
        locked = lock_room(room.pk)
        target = (
            RoomMembership.objects.select_for_update()
            .select_related("user")
            .filter(room=locked, user_id=target_user_id, left_at__isnull=True)
            .first()
        )
        if target is None:
            raise DomainError("NOT_FOUND", "That user is not in this room.", 404)
        if target.role == role:
            return target
        if target.user_id == actor.pk and role != RoomMembership.Role.HOST:
            raise ValidationError({"role": ["Transfer HOST to someone else before stepping down."]})

        if role == RoomMembership.Role.HOST:
            RoomMembership.objects.filter(room=locked, role=RoomMembership.Role.HOST).update(
                role=RoomMembership.Role.CO_DJ
            )
            locked.host_id = target.user_id
            locked.save(update_fields=["host"])
        target.role = role
        target.save(update_fields=["role"])
        emit(
            locked,
            RoomEvent.Type.ROLE_CHANGED,
            actor=actor,
            user_id=target.user_id,
            display_name=target.user.display_name,
            role=role,
        )
        bump(locked)
        return target


def finish_current_item(room: Room, status: str, reason: str) -> None:
    item = room.current_queue_item
    if item is None:
        return
    item.status = status
    item.ended_at = now()
    item.end_reason = reason
    item.save(update_fields=["status", "ended_at", "end_reason"])


def end_room(room: Room, actor) -> Room:
    from apps.ai_dj.service import safe_generate_final

    ended = _end_room(room, actor)
    safe_generate_final(ended)  # after commit: the final recap is frozen
    return ended


@retry_on_deadlock
def _end_room(room: Room, actor) -> Room:
    from apps.queue_eng.models import QueueItem

    with transaction.atomic():
        locked = lock_room(room.pk)
        finish_current_item(locked, QueueItem.Status.PLAYED, QueueItem.EndReason.COMPLETED)
        t = now()
        locked.state = Room.State.ENDED
        locked.ended_at = t
        locked.current_queue_item = None
        locked.track_started_at = None
        locked.paused_offset_ms = 0
        locked.save(
            update_fields=[
                "state",
                "ended_at",
                "current_queue_item",
                "track_started_at",
                "paused_offset_ms",
            ]
        )
        emit(locked, RoomEvent.Type.ROOM_ENDED, actor=actor)
        bump(locked)
    return locked
