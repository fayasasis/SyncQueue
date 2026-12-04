"""Recap generation and caching (§7.10 Caching, §6.11)."""

import logging
from datetime import timedelta

from django.db import transaction

from apps.ai_dj import badges, narrative
from apps.ai_dj.models import SessionRecap
from apps.ai_dj.recap import compute_stats
from apps.core.timeutils import now
from apps.rooms.models import Room

log = logging.getLogger(__name__)
REGENERATE_EVERY = timedelta(seconds=60)


def build(room: Room, *, allow_llm: bool) -> dict:
    stats = compute_stats(room)
    users = stats.pop("users")
    names = {uid: s["display_name"] for uid, s in users.items()}
    text = narrative.template_text(stats, names)
    polished = False
    if allow_llm:
        text, polished = narrative.polish(text, stats)
    return {
        "summary_text": text,
        "stats_json": {**stats, "users": list(users.values()), "polished": polished},
        "badges_json": badges.assign(users),
    }


def _save(room: Room, data: dict, *, final: bool) -> SessionRecap:
    recap, _ = SessionRecap.objects.update_or_create(
        room=room,
        defaults={
            **data,
            "generated_at": now(),
            "is_final": final,
            "source_version": room.state_version,
        },
    )
    return recap


def get_or_generate(room: Room) -> tuple[SessionRecap, bool]:
    """Returns ``(recap, stale)``."""
    existing = SessionRecap.objects.filter(room=room).first()
    if existing and (existing.is_final or existing.source_version == room.state_version):
        return existing, False
    if room.is_ended:
        return generate_final(room), False
    if existing and now() - existing.generated_at < REGENERATE_EVERY:
        return existing, True
    return _save(room, build(room, allow_llm=False), final=False), False


def generate_final(room: Room) -> SessionRecap:
    with transaction.atomic():
        locked = Room.objects.select_for_update().get(pk=room.pk)
        existing = SessionRecap.objects.filter(room=locked, is_final=True).first()
        if existing:
            return existing
        return _save(locked, build(locked, allow_llm=True), final=True)


def safe_generate_final(room: Room) -> None:
    try:
        generate_final(room)
    except Exception:
        log.exception("final_recap_failed", extra={"room_code": room.code})
