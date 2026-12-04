from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import F

from apps.core.db import retry_on_deadlock
from apps.core.exceptions import NotAMember
from apps.core.timeutils import ms_between, now
from apps.rooms.models import Room, RoomEvent, RoomMembership
from apps.rooms.services.events import bump, emit
from apps.rooms.services.locking import lock_room


def _cfg(key: str) -> int:
    return settings.SYNCQ[key]


@retry_on_deadlock
def join(room: Room, user) -> RoomMembership:
    with transaction.atomic():
        locked = lock_room(room.pk)
        t = now()
        membership, created = RoomMembership.objects.get_or_create(
            room=locked, user=user, defaults={"last_seen_at": t}
        )
        if created or membership.left_at is not None:
            membership.left_at = None
            membership.last_seen_at = t
            membership.save(update_fields=["left_at", "last_seen_at"])
            emit(locked, RoomEvent.Type.JOINED, actor=user, rejoin=not created)
            bump(locked)
        else:
            touch(membership)
        return membership


@retry_on_deadlock
def leave(room: Room, user) -> None:
    with transaction.atomic():
        locked = lock_room(room.pk)
        membership = get_membership(locked, user)
        t = now()
        delta = min(max(ms_between(membership.last_seen_at, t), 0), _cfg("ACTIVE_WINDOW_S") * 1000)
        membership.left_at = t
        membership.total_present_ms = F("total_present_ms") + delta
        membership.save(update_fields=["left_at", "total_present_ms"])
        emit(locked, RoomEvent.Type.LEFT, actor=user)
        bump(locked)


def heartbeat(membership: RoomMembership) -> bool:
    """Throttled presence write; returns True when a row was updated."""
    write_s = _cfg("HEARTBEAT_WRITE_S")
    t = now()
    if membership.last_seen_at >= t - timedelta(seconds=write_s):
        return False  # not due; skip the round-trip entirely
    updated = RoomMembership.objects.filter(
        pk=membership.pk, last_seen_at__lt=t - timedelta(seconds=write_s)
    ).update(last_seen_at=t, total_present_ms=F("total_present_ms") + write_s * 1000)
    if updated:
        membership.last_seen_at = t
    return bool(updated)


def touch(membership: RoomMembership) -> None:
    t = now()
    RoomMembership.objects.filter(pk=membership.pk).update(last_seen_at=t)
    membership.last_seen_at = t


def active_cutoff():
    return now() - timedelta(seconds=_cfg("ACTIVE_WINDOW_S"))


def active_members(room_id: int):
    return RoomMembership.objects.filter(
        room_id=room_id, left_at__isnull=True, last_seen_at__gte=active_cutoff()
    )


def active_count(room_id: int) -> int:
    return active_members(room_id).count()


def is_active(membership: RoomMembership) -> bool:
    return membership.left_at is None and membership.last_seen_at >= active_cutoff()


def get_membership(room: Room, user) -> RoomMembership:
    membership = RoomMembership.objects.filter(room=room, user=user, left_at__isnull=True).first()
    if membership is None:
        raise NotAMember()
    return membership
