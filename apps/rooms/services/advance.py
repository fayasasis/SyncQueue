"""Exactly-once, server-authoritative track transitions (§7.4, ADR-03, ADR-08)."""

import logging
from datetime import timedelta

from django.db import transaction

from apps.core.db import retry_on_deadlock
from apps.core.timeutils import now
from apps.queue_eng.models import QueueItem
from apps.queue_eng.services.ranking import ranked_queue
from apps.rooms.models import Room, RoomEvent
from apps.rooms.services.events import bump, emit
from apps.rooms.services.locking import lock_room
from apps.rooms.services.playback_source import resolve

log = logging.getLogger(__name__)

END_GRACE_MS = 750
SKIP_REASONS = ("VOTE_SKIP", "HOST_SKIP")
DEFAULT_DURATION_MS = 180_000


def _finish_status(reason: str) -> str:
    if reason in SKIP_REASONS:
        return QueueItem.Status.SKIPPED
    if reason == QueueItem.EndReason.REMOVED:
        return QueueItem.Status.REMOVED
    return QueueItem.Status.PLAYED


def _next_playable(room: Room):
    for candidate in ranked_queue(room.pk).select_for_update(of=("self",))[:20]:
        source = resolve(candidate.track)
        if source is not None:
            return candidate, source
        candidate.status = QueueItem.Status.REMOVED
        candidate.end_reason = QueueItem.EndReason.REMOVED
        candidate.ended_at = now()
        candidate.save(update_fields=["status", "end_reason", "ended_at"])
    return None, None


@retry_on_deadlock
def _advance(room_id: int, expected_item_id: int | None, reason: str) -> bool:
    with transaction.atomic():
        room = lock_room(room_id)
        if room.current_queue_item_id != expected_item_id:
            return False  # someone else already advanced (CAS)
        t = now()
        if room.current_queue_item_id:
            current = (
                QueueItem.objects.select_for_update(of=("self",))
                .select_related("track")
                .get(pk=room.current_queue_item_id)
            )
            current.status = _finish_status(reason)
            current.ended_at = t
            current.end_reason = reason
            current.save(update_fields=["status", "ended_at", "end_reason"])
            if current.status == QueueItem.Status.SKIPPED:
                emit(
                    room,
                    RoomEvent.Type.SKIPPED,
                    title=current.track.title,
                    reason=reason,
                    queue_item_id=current.pk,
                )

        nxt, source = _next_playable(room)
        if nxt is None:
            room.current_queue_item = None
            room.state = Room.State.IDLE
            room.track_started_at = None
            room.paused_offset_ms = 0
        else:
            kind, _, _, duration = source
            nxt.status = QueueItem.Status.PLAYING
            nxt.started_at = t
            nxt.playback_source = kind
            nxt.playback_duration_ms = duration or DEFAULT_DURATION_MS
            nxt.save(
                update_fields=["status", "started_at", "playback_source", "playback_duration_ms"]
            )
            room.current_queue_item = nxt
            room.track_started_at = t
            room.paused_offset_ms = 0
            room.state = Room.State.PLAYING
            emit(
                room,
                RoomEvent.Type.TRACK_STARTED,
                queue_item_id=nxt.pk,
                title=nxt.track.title,
                artist=nxt.track.artist,
                ai=nxt.is_ai_pick,
            )
        room.save(
            update_fields=["current_queue_item", "state", "track_started_at", "paused_offset_ms"]
        )
        bump(room)
    log.info(
        "advance",
        extra={
            "room_id": room_id,
            "reason": reason,
            "from_item": expected_item_id,
            "to_item": room.current_queue_item_id,
            "state": room.state,
        },
    )
    return True


def advance(room_id: int, expected_item_id: int | None, reason: str) -> bool:
    advanced = _advance(room_id, expected_item_id, reason)
    if advanced:
        after_change(room_id)
    return advanced


def after_change(room_id: int) -> None:
    """Post-commit hooks: Auto-DJ lookahead and (flagged) YouTube resolution of the next
    track. Never lets a hook failure escape."""
    try:
        from apps.ai_dj.lookahead import autodj_hook

        autodj_hook(room_id)
    except Exception:
        log.exception("autodj_hook_failed", extra={"room_id": room_id})
    try:
        _resolve_youtube_lookahead(room_id)
    except Exception:
        log.exception("youtube_lookahead_failed", extra={"room_id": room_id})


def _resolve_youtube_lookahead(room_id: int) -> None:
    from django.conf import settings

    if not settings.SYNCQ["YOUTUBE_ENABLED"]:
        return
    from apps.ai_dj.lookahead import spawn
    from apps.catalog.providers import youtube

    nxt = ranked_queue(room_id).first()
    if nxt is not None and youtube.should_resolve(nxt.track):
        spawn(_resolve_in_thread, nxt.track)


def _resolve_in_thread(track) -> None:
    from django.db import connection

    from apps.catalog.providers import youtube

    try:
        youtube.resolve(track)
    finally:
        connection.close()


def track_end(room: Room):
    item = room.current_queue_item
    if room.state != Room.State.PLAYING or item is None or room.track_started_at is None:
        return None
    return room.track_started_at + timedelta(
        milliseconds=(item.playback_duration_ms or DEFAULT_DURATION_MS) + END_GRACE_MS
    )


def maybe_advance_lazily(room: Room) -> bool:
    """Called from GET /state/ without a lock; ``advance`` re-checks under lock (CAS)."""
    end = track_end(room)
    if end is not None and now() >= end:
        return advance(room.pk, room.current_queue_item_id, QueueItem.EndReason.COMPLETED)
    return False
