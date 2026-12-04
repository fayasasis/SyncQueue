"""Room chat. Messages travel to clients as CHAT events (same polling stream, no new transport)."""

import logging
import re

from django.db import transaction
from rest_framework.exceptions import ValidationError

from apps.core.db import retry_on_deadlock
from apps.core.exceptions import DomainError, ForbiddenRole
from apps.rooms.models import ChatMessage, Room, RoomEvent, RoomMembership
from apps.rooms.services.events import bump, emit
from apps.rooms.services.locking import lock_room
from apps.rooms.services.membership import get_membership

log = logging.getLogger(__name__)
HISTORY = 50
MODERATORS = (RoomMembership.Role.HOST, RoomMembership.Role.CO_DJ)
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


def clean(body: str) -> str:
    text = " ".join(_CONTROL.sub("", body or "").split())
    if not text:
        raise ValidationError({"body": ["Write something first."]})
    if len(text) > ChatMessage.MAX_LENGTH:
        raise ValidationError({"body": [f"Keep it under {ChatMessage.MAX_LENGTH} characters."]})
    return text


def message_dict(m: ChatMessage) -> dict:
    from apps.ai_dj.vibe import describe
    from apps.core.timeutils import to_ms

    return {
        "id": m.pk,
        "user_id": m.user_id,
        "display_name": m.user.display_name,
        "avatar_color": m.user.avatar_color,
        "body": m.body,
        "vibe": m.vibe,
        "vibe_text": describe(m.vibe),
        "at_ms": to_ms(m.created_at),
    }


def send(room: Room, user, body: str) -> ChatMessage:
    from apps.ai_dj.vibe import parse_request

    text = clean(body)
    vibe = parse_request(text)
    message = _send(room, user, text, vibe)
    if vibe:
        _refresh_auto_dj(room.pk, vibe)
    return message


@retry_on_deadlock
def _send(room: Room, user, text: str, vibe: dict | None) -> ChatMessage:
    with transaction.atomic():
        locked = lock_room(room.pk)
        get_membership(locked, user)
        message = ChatMessage.objects.create(room=locked, user=user, body=text, vibe=vibe)
        message.user = user
        if vibe:
            from apps.ai_dj import vibe as dj_vibe

            dj_vibe.remember(locked, message.pk, vibe)
            locked.save(update_fields=["dj_requests"])
        emit(locked, RoomEvent.Type.CHAT, actor=user, **message_dict(message))
        bump(locked)
        return message


@retry_on_deadlock
def hide(room: Room, actor, message_id: int) -> None:
    with transaction.atomic():
        locked = lock_room(room.pk, allow_ended=True)
        membership = get_membership(locked, actor)
        message = ChatMessage.objects.select_for_update().filter(room=locked, pk=message_id).first()
        if message is None:
            raise DomainError("NOT_FOUND", "That message doesn't exist.", 404)
        if membership.role not in MODERATORS and message.user_id != actor.pk:
            raise ForbiddenRole()
        if message.is_hidden:
            return
        message.is_hidden = True
        message.hidden_by = actor
        message.save(update_fields=["is_hidden", "hidden_by"])
        from apps.ai_dj import vibe as dj_vibe

        if dj_vibe.forget(locked, message.pk):  # a hidden request stops steering Auto-DJ
            locked.save(update_fields=["dj_requests"])
        emit(locked, RoomEvent.Type.CHAT_HIDDEN, actor=actor, message_id=message.pk)
        bump(locked)


def history(room: Room, before_id: int | None = None) -> list[dict]:
    qs = ChatMessage.objects.filter(room=room, is_hidden=False).select_related("user")
    if before_id:
        qs = qs.filter(pk__lt=before_id)
    rows = list(qs.order_by("-pk")[:HISTORY])
    return [message_dict(m) for m in reversed(rows)]


def _refresh_auto_dj(room_id: int, vibe: dict) -> None:
    """A fresh request replaces the waiting AI pick so the room hears it on the next track, and
    pulls matching tracks from the providers in the background if the catalog is thin."""
    from apps.ai_dj.lookahead import refresh_pending_pick, request_refill

    try:
        refresh_pending_pick(room_id)
        request_refill(room_id, vibe)
    except Exception:  # chat must never fail because of Auto-DJ
        log.exception("vibe_refresh_failed", extra={"room_id": room_id})
