"""Zero-silence Auto-DJ: one AI pick waiting whenever users haven't queued anything (§7.9)."""

import logging
import threading

from django.core.cache import cache
from django.db import connection, transaction

from apps.ai_dj import vectors
from apps.ai_dj.recommender import MIN_POOL, recommend
from apps.core.ratelimit import ROOM_REFILL, try_acquire
from apps.queue_eng.models import QueueItem
from apps.rooms.models import Room, RoomEvent
from apps.rooms.services.events import bump, emit
from apps.rooms.services.locking import lock_room

log = logging.getLogger(__name__)
LAZY_THROTTLE_S = 5


def needs_pick(room: Room) -> bool:
    return (
        room.auto_dj_enabled
        and room.state in (Room.State.PLAYING, Room.State.IDLE)
        and not QueueItem.objects.filter(room=room, status=QueueItem.Status.QUEUED).exists()
    )


def has_history(room: Room) -> bool:
    return QueueItem.objects.filter(
        room=room, status__in=(QueueItem.Status.PLAYED, QueueItem.Status.SKIPPED)
    ).exists()


def autodj_hook(room_id: int, *, throttle: bool = False) -> QueueItem | None:
    """Called after queue/playback changes. ``throttle`` limits lazy (poll-driven) checks to
    once per 5 s per room; transition-driven calls are already exactly-once."""
    room = Room.objects.select_related("current_queue_item__track").filter(pk=room_id).first()
    if room is None or room.state == Room.State.ENDED or not needs_pick(room):
        return None
    if room.state == Room.State.IDLE and not has_history(room):
        return None  # never auto-start a fresh room
    if throttle and not cache.add(f"autodj:{room_id}", 1, LAZY_THROTTLE_S):
        return None

    pick = recommend(room)  # outside any lock
    if pick.track is None:
        schedule_refill(room, pick.target)
        return None

    start = False
    with transaction.atomic():
        locked = lock_room(room_id)
        if not needs_pick(locked):  # re-check under lock
            return None
        item = QueueItem.objects.create(
            room=locked, track=pick.track, added_by=None, is_ai_pick=True
        )
        emit(
            locked,
            RoomEvent.Type.AUTO_DJ_PICK,
            title=pick.track.title,
            artist=pick.track.artist,
            queue_item_id=item.pk,
            score=round(pick.score, 3),
        )
        bump(locked)
        start = locked.state == Room.State.IDLE
    if start:
        from apps.rooms.services.advance import advance

        # advance() re-runs this hook, which queues the next lookahead pick; recursion stops
        # because a QUEUED pick then exists.
        advance(room_id, None, "COMPLETED")
    if pick.candidates < MIN_POOL:
        schedule_refill(room, pick.target)
    return item


def refresh_pending_pick(room_id: int) -> QueueItem | None:
    """Drop the waiting, untouched AI pick and choose again (after an "@dj" vibe request).

    Picks that someone voted on or pinned are the crowd's now and stay put.
    """
    with transaction.atomic():
        locked = lock_room(room_id)
        stale = list(
            QueueItem.objects.select_for_update().filter(
                room=locked,
                status=QueueItem.Status.QUEUED,
                is_ai_pick=True,
                vote_score=0,
                is_pinned=False,
            )
        )
        if not stale:
            return None
        QueueItem.objects.filter(pk__in=[i.pk for i in stale]).update(
            status=QueueItem.Status.REMOVED, end_reason=QueueItem.EndReason.REMOVED
        )
        bump(locked)
    return autodj_hook(room_id)


def request_refill(room_id: int, vibe: dict) -> bool:
    """Fetch tracks for an "@dj" request in the background, then re-pick with them."""
    terms = [*vibe.get("languages", []), *vibe.get("moods", []), *vibe.get("genres", [])]
    if not terms or not try_acquire(ROOM_REFILL(room_id)):
        return False
    queries = [" ".join(terms[:3]), *terms[:2]]
    spawn(_refill_then_repick, room_id, list(dict.fromkeys(queries)))
    return True


def _refill_then_repick(room_id: int, queries: list[str]) -> None:
    _refill(room_id, queries)
    try:
        refresh_pending_pick(room_id)
    except Exception:
        log.exception("autodj_repick_failed", extra={"room_id": room_id})
    finally:
        connection.close()


def refill_queries(target) -> list[str]:
    lang, mood, genre = vectors.top_blocks(target)
    queries = [
        " ".join(x for x in (lang, mood, genre) if x),
        " ".join(x for x in (lang, mood) if x),
        " ".join(x for x in (mood, genre) if x),
    ]
    return [q for q in dict.fromkeys(queries) if q] or ["chill lofi"]


def _refill(room_id: int, queries: list[str]) -> None:
    from apps.catalog.hydrator import hydrate

    try:
        hydrate(queries)
    except Exception:
        log.exception("autodj_refill_failed", extra={"room_id": room_id})
    finally:
        connection.close()


def spawn(fn, *args) -> None:
    threading.Thread(target=fn, args=args, daemon=True).start()


def schedule_refill(room: Room, target) -> bool:
    if not try_acquire(ROOM_REFILL(room.pk)):
        return False
    spawn(_refill, room.pk, refill_queries(target))
    return True
