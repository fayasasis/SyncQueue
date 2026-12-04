"""Atomic, capped, duplicate-safe queueing (§7.7 Enqueue, FR-2.2, FR-4.3)."""

from dataclasses import dataclass, field

from django.db import transaction

from apps.catalog.models import Track
from apps.core.db import retry_on_deadlock
from apps.core.exceptions import DomainError, DuplicateInQueue, QueueCapReached
from apps.queue_eng.models import QueueItem
from apps.queue_eng.services.ranking import ACTIVE_STATUSES
from apps.rooms.models import Room, RoomEvent, RoomMembership
from apps.rooms.services.advance import advance, after_change
from apps.rooms.services.events import bump, emit
from apps.rooms.services.locking import lock_room
from apps.rooms.services.membership import get_membership
from apps.rooms.services.playback_source import is_playable

HARD_CEILING = 100
MAX_BULK = 50
MODERATORS = (RoomMembership.Role.HOST, RoomMembership.Role.CO_DJ)


@dataclass
class EnqueueResult:
    accepted: list[QueueItem] = field(default_factory=list)
    rejected: list[tuple[int, str]] = field(default_factory=list)
    cap: int = 0


@retry_on_deadlock
def _enqueue(room_id: int, user, track_ids: list[int], bulk: bool) -> tuple[EnqueueResult, bool]:
    with transaction.atomic():
        room = lock_room(room_id)  # serializes cap checks (ADR-08)
        membership = get_membership(room, user)
        live = set(
            QueueItem.objects.filter(room=room, status__in=ACTIVE_STATUSES).values_list(
                "track_id", flat=True
            )
        )
        total_queued = QueueItem.objects.filter(room=room, status=QueueItem.Status.QUEUED).count()
        mine = QueueItem.objects.filter(
            room=room, status=QueueItem.Status.QUEUED, added_by=user
        ).count()
        exempt = bulk and membership.role in MODERATORS
        ceiling_left = max(HARD_CEILING - total_queued, 0)
        allowed = ceiling_left if exempt else min(room.max_tracks_per_user - mine, ceiling_left)
        result = EnqueueResult(cap=room.max_tracks_per_user)

        tracks = Track.objects.in_bulk(track_ids)
        for tid in dict.fromkeys(track_ids):
            track = tracks.get(tid)
            if track is None:
                result.rejected.append((tid, "NOT_FOUND"))
            elif tid in live:
                result.rejected.append((tid, "DUPLICATE"))
            elif not is_playable(track):
                result.rejected.append((tid, "NOT_PLAYABLE"))
            elif len(result.accepted) >= allowed:
                result.rejected.append((tid, "CAP_REACHED"))
            else:
                result.accepted.append(QueueItem(room=room, track=track, added_by=user))
                live.add(tid)

        if result.accepted:
            QueueItem.objects.bulk_create(result.accepted)
            first = result.accepted[0].track
            if len(result.accepted) > 1:
                emit(
                    room,
                    RoomEvent.Type.BULK_QUEUED,
                    actor=user,
                    count=len(result.accepted),
                    title=first.title,
                )
            else:
                emit(
                    room, RoomEvent.Type.QUEUED, actor=user, title=first.title, artist=first.artist
                )
            bump(room)
        autoplay = (
            bool(result.accepted) and room.state == Room.State.IDLE and room.autoplay_on_first_add
        )
        return result, autoplay


def enqueue(room: Room, user, track_ids: list[int], *, bulk: bool) -> EnqueueResult:
    result, autoplay = _enqueue(room.pk, user, track_ids, bulk)
    if autoplay:
        advance(room.pk, None, QueueItem.EndReason.COMPLETED)
    elif result.accepted:
        after_change(room.pk)
    if not result.accepted and not bulk and result.rejected:
        reason = result.rejected[0][1]
        if reason == "DUPLICATE":
            raise DuplicateInQueue()
        if reason == "CAP_REACHED":
            err = QueueCapReached()
            err.message = f"You already have {result.cap} tracks queued."
            err.details = {"cap": result.cap}
            raise err
        if reason == "NOT_PLAYABLE":
            raise DomainError("NOT_PLAYABLE", "This track has no playable source.", 422)
        raise DomainError("NOT_FOUND", "Track not found.", 404)
    return result
