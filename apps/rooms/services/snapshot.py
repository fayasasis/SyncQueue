"""Versioned delta snapshot behind ``GET /api/rooms/{code}/state/`` (ADR-02, §8.7)."""

from django.conf import settings
from django.db.models import F, FilteredRelation, Q
from django.shortcuts import get_object_or_404

from apps.catalog.serializers import artwork, playable_preview
from apps.core.exceptions import NotAMember
from apps.core.timeutils import now as _now
from apps.core.timeutils import to_ms
from apps.queue_eng.models import QueueVote, RoomSharedCrate
from apps.queue_eng.services.ranking import ranked_queue
from apps.rooms.models import Room, RoomEvent, RoomMembership
from apps.rooms.serializers import room_settings
from apps.rooms.services import codes, host_transfer
from apps.rooms.services.advance import maybe_advance_lazily
from apps.rooms.services.membership import active_cutoff, heartbeat
from apps.rooms.services.playback_source import playback_url
from apps.rooms.services.skip import maybe_skip_quorum_lazily, skip_status

MAX_QUEUE = 50
MAX_EVENTS = 50
MAX_CRATES = 20
MODERATORS = (RoomMembership.Role.HOST, RoomMembership.Role.CO_DJ)


def _user(u) -> dict | None:
    if u is None:
        return None
    return {"id": u.pk, "display_name": u.display_name, "avatar_color": u.avatar_color}


def track_dict(t) -> dict:
    return {
        "id": t.pk,
        "title": t.title,
        "artist": t.artist,
        "album": t.album,
        "artwork_url": artwork(t),
        "preview_url": playable_preview(t),
        "duration_ms": t.duration_ms,
        "bpm": t.bpm,
        "energy": t.energy_score,
        "mood_tags": [m for m in (t.mood_tags or "").split(",") if m],
        "genre": t.genre,
        "language": t.language,
        "source": t.source,
        "has_full_stream": bool(t.stream_url),
    }


def event_dict(e: RoomEvent) -> dict:
    return {
        "id": e.pk,
        "type": e.type,
        "actor": e.actor.display_name if e.actor_id else None,
        "actor_id": e.actor_id,
        "payload": e.payload,
        "at_ms": to_ms(e.created_at),
    }


def _load_room(code: str, *, full: bool = False) -> Room:
    """Light load (room + current item for the end-of-track check) unless ``full``."""
    qs = Room.objects.select_related("current_queue_item")
    if full:
        qs = Room.objects.select_related(
            "current_queue_item__track", "current_queue_item__added_by"
        ).defer("current_queue_item__track__feature_vec")
    return get_object_or_404(qs, code=codes.normalize(code))


def _load_room_and_membership(code: str, user) -> tuple[Room, RoomMembership]:
    """Hot path: one round-trip for the room, its current item and the caller's membership."""
    room = get_object_or_404(
        Room.objects.select_related("current_queue_item")
        .annotate(
            mine=FilteredRelation(
                "memberships",
                condition=Q(memberships__user=user, memberships__left_at__isnull=True),
            )
        )
        .annotate(_m_id=F("mine__id"), _m_role=F("mine__role"), _m_seen=F("mine__last_seen_at")),
        code=codes.normalize(code),
    )
    if room._m_id is None:
        raise NotAMember()
    membership = RoomMembership(
        pk=room._m_id,
        room_id=room.pk,
        user_id=user.pk,
        role=room._m_role,
        last_seen_at=room._m_seen,
    )
    return room, membership


def playback_block(room: Room) -> dict:
    item = room.current_queue_item if room.state != Room.State.IDLE else None
    block = {
        "state": room.state,
        "queue_item_id": item.pk if item else None,
        "source": item.playback_source if item else None,
        "url": None,
        "youtube_video_id": None,
        "started_at_ms": to_ms(room.track_started_at) if room.state == Room.State.PLAYING else None,
        "paused_offset_ms": room.paused_offset_ms,
        "duration_ms": item.playback_duration_ms if item else None,
        "track": None,
        "added_by": None,
        "is_ai_pick": False,
        "reactions": {},
    }
    if item:
        block["url"], block["youtube_video_id"] = playback_url(item)
        block["track"] = track_dict(item.track)
        block["added_by"] = _user(item.added_by)
        block["is_ai_pick"] = item.is_ai_pick
        block["reactions"] = item.reaction_counts or {}
    return block


TRACK_VALUE_FIELDS = (
    "id",
    "title",
    "artist",
    "album",
    "artwork_url",
    "preview_url",
    "stream_url",
    "duration_ms",
    "bpm",
    "energy_score",
    "mood_tags",
    "genre",
    "language",
    "source",
)


def track_row_dict(row: dict, prefix: str = "") -> dict:
    """``track_dict`` for a ``.values()`` row (hot paths skip model instantiation)."""
    s = settings.SYNCQ
    source = row[f"{prefix}source"]
    preview = row[f"{prefix}preview_url"]
    if source == "ITUNES" and not s["ITUNES_ENABLED"]:
        preview = None
    return {
        "id": row[f"{prefix}id"],
        "title": row[f"{prefix}title"],
        "artist": row[f"{prefix}artist"],
        "album": row[f"{prefix}album"],
        "artwork_url": row[f"{prefix}artwork_url"] if s["PROVIDER_ARTWORK_ENABLED"] else "",
        "preview_url": preview,
        "duration_ms": row[f"{prefix}duration_ms"],
        "bpm": row[f"{prefix}bpm"],
        "energy": row[f"{prefix}energy_score"],
        "mood_tags": [m for m in (row[f"{prefix}mood_tags"] or "").split(",") if m],
        "genre": row[f"{prefix}genre"],
        "language": row[f"{prefix}language"],
        "source": source,
        "has_full_stream": bool(row[f"{prefix}stream_url"]),
    }


def _queue(room: Room, user) -> list[dict]:
    rows = list(
        ranked_queue(room.pk).values(
            "id",
            "vote_score",
            "is_pinned",
            "is_ai_pick",
            "created_at",
            "added_by_id",
            "added_by__display_name",
            "added_by__avatar_color",
            *(f"track__{f}" for f in TRACK_VALUE_FIELDS),
        )[:MAX_QUEUE]
    )
    mine = dict(
        QueueVote.objects.filter(queue_item__in=[r["id"] for r in rows], user=user).values_list(
            "queue_item_id", "vote_value"
        )
    )
    return [
        {
            "id": r["id"],
            "rank": n,
            "track": track_row_dict(r, "track__"),
            "added_by": (
                {
                    "id": r["added_by_id"],
                    "display_name": r["added_by__display_name"],
                    "avatar_color": r["added_by__avatar_color"],
                }
                if r["added_by_id"]
                else None
            ),
            "vote_score": r["vote_score"],
            "my_vote": mine.get(r["id"], 0),
            "is_pinned": r["is_pinned"],
            "is_ai_pick": r["is_ai_pick"],
            "is_mine": r["added_by_id"] == user.pk,
            "created_at_ms": to_ms(r["created_at"]),
        }
        for n, r in enumerate(rows, start=1)
    ]


def _members(room: Room) -> list[dict]:
    cutoff = active_cutoff()
    rows = list(
        RoomMembership.objects.filter(room=room, left_at__isnull=True)
        .order_by("joined_at")
        .values("user_id", "user__display_name", "user__avatar_color", "role", "last_seen_at")
    )
    host_seen = next((m["last_seen_at"] for m in rows if m["role"] == "HOST"), None)
    if room.state != Room.State.ENDED and host_transfer.host_is_idle(room, host_seen):
        host_transfer.maybe_transfer(room)  # lazy hand-off; the next poll shows the new host
    return [
        {
            "user_id": m["user_id"],
            "display_name": m["user__display_name"],
            "avatar_color": m["user__avatar_color"],
            "role": m["role"],
            "active": m["last_seen_at"] >= cutoff,
        }
        for m in rows
    ]


def _crates(room: Room) -> list[dict]:
    rows = (
        RoomSharedCrate.objects.filter(room=room)
        .select_related("shared_by")
        .order_by("-last_shared_at")[:MAX_CRATES]
    )
    return [
        {
            "id": c.pk,
            "title": c.title,
            "shared_by": c.shared_by.display_name if c.shared_by_id else None,
            "track_count": c.track_count,
            "search_cache_id": c.search_cache_id,
            "last_shared_at_ms": to_ms(c.last_shared_at),
        }
        for c in rows
    ]


def state(code: str, user, since_version: int | None, after_event_id: int | None) -> dict:
    room, membership = _load_room_and_membership(code, user)
    heartbeat(membership)

    full = False
    skip = skip_status(room, user)
    if room.state != Room.State.ENDED and _lazy_checks(room, skip):
        room, full = _load_room(code, full=True), True
        skip = skip_status(room, user)
    unchanged = since_version is not None and since_version == room.state_version
    # Every emit() commits together with a bump(), so an unchanged version proves there are
    # no unseen events when the client echoes the cursor from that same response.
    events = (
        []
        if unchanged and after_event_id is not None
        else list(
            RoomEvent.objects.filter(room=room, pk__gt=after_event_id or 0)
            .select_related("actor")
            .order_by("pk")[:MAX_EVENTS]
        )
    )
    base = {
        "version": room.state_version,
        "server_now_ms": to_ms(_now()),
        "skip": skip,
        "active_listeners": skip["active_listeners"],
        "events": [event_dict(e) for e in events],
        "last_event_id": events[-1].pk if events else after_event_id,
    }
    if unchanged:
        return {"changed": False, **base}

    if not full:
        # Reported version stays the light read's; a newer write just triggers another delta.
        room = _load_room(code, full=True)
    queue = _queue(room, user)
    if not queue and room.auto_dj_enabled and room.state == Room.State.PLAYING:
        _lazy_autodj(room.pk)  # safety net; the next poll shows the pick
    return {
        "changed": True,
        **base,
        "room": {
            "code": room.code,
            "display_code": room.display_code,
            "name": room.name,
            "state": room.state,
            "host_id": room.host_id,
            "settings": room_settings(room),
        },
        "me": {
            "user_id": user.pk,
            "role": membership.role,
            "my_active_count": sum(1 for q in queue if q["is_mine"]),
            "cap": room.max_tracks_per_user,
            "can": {
                "playback": membership.role == RoomMembership.Role.HOST,
                "moderate": membership.role in MODERATORS,
            },
        },
        "playback": playback_block(room),
        "queue": queue,
        "members": _members(room),
        "crates": _crates(room),
        "features": {"youtube": settings.SYNCQ["YOUTUBE_ENABLED"]},
    }


def _lazy_checks(room: Room, skip: dict) -> bool:
    """Server-authoritative progress driven by polls; returns True if the room changed."""
    return maybe_advance_lazily(room) or maybe_skip_quorum_lazily(room, skip)


def _lazy_autodj(room_id: int) -> None:
    from apps.ai_dj.lookahead import autodj_hook

    try:
        autodj_hook(room_id, throttle=True)
    except Exception:  # never fail a poll because of Auto-DJ
        import logging

        logging.getLogger(__name__).exception("lazy_autodj_failed")
