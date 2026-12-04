"""Session Vibe Recap statistics (FR-6.1, FR-6.2, §7.10)."""

from collections import Counter, defaultdict
from zoneinfo import ZoneInfo

import numpy as np

from apps.core.timeutils import ms_between
from apps.queue_eng.models import QueueItem, QueueVote, Reaction, RoomSharedCrate, SkipVote
from apps.rooms.models import ChatMessage, Room, RoomEvent, RoomMembership

NIGHT_END_HOUR = 5
ARC_SLOPE = 0.1
ARC_STD = 0.2
ARC_LAND = 0.15


def _mean(values) -> float:
    return float(np.mean(values)) if len(values) else 0.0


def arc_shape(energies: list[float]) -> str:
    """Deterministic shape of the energy series (?7.10 thresholds).

    Pattern shapes are checked before the overall trend: a linear slope over normalized time
    is dominated by where the session ends, so a hill or a zig-zag would otherwise read as a
    cool-down or slow burn. ROLLERCOASTER uses the variance left after removing the trend.
    """
    if len(energies) < 2:
        return "STEADY_CRUISE"
    series = np.asarray(energies, dtype=float)
    x = np.linspace(0, 1, len(series))
    slope, intercept = (float(v) for v in np.polyfit(x, series, 1))
    rolling = [float(series[max(0, i - 2) : i + 1].mean()) for i in range(len(series))]
    peak, peak_at = max(rolling), int(np.argmax(rolling))
    third = len(series) / 3
    if (
        third <= peak_at < 2 * third
        and _mean(series[-3:]) < peak - ARC_LAND
        and _mean(series[:3]) < peak - ARC_LAND
    ):
        return "PEAK_AND_LAND"
    if float((series - (slope * x + intercept)).std()) > ARC_STD:
        return "ROLLERCOASTER"
    if slope > ARC_SLOPE:
        return "SLOW_BURN"
    if slope < -ARC_SLOPE:
        return "COOL_DOWN"
    return "STEADY_CRUISE"


def _peak_listeners(room: Room) -> int:
    present, peak = set(), 0
    events = RoomEvent.objects.filter(room=room, type__in=["JOINED", "LEFT"]).order_by("pk")
    for actor_id, kind in events.values_list("actor_id", "type"):
        if kind == "JOINED":
            present.add(actor_id)
        else:
            present.discard(actor_id)
        peak = max(peak, len(present))
    return max(peak, 1 if RoomMembership.objects.filter(room=room).exists() else 0)


def compute_stats(room: Room) -> dict:
    items = list(
        QueueItem.objects.filter(room=room).select_related("track").order_by("started_at", "pk")
    )
    finished = [i for i in items if i.status in ("PLAYED", "SKIPPED") and i.started_at]
    completed = [i for i in finished if i.end_reason == "COMPLETED"]
    vote_skipped = [i for i in finished if i.end_reason == "VOTE_SKIP"]
    listening = 0
    for i in finished:
        if i.ended_at:
            span = ms_between(i.started_at, i.ended_at)
            listening += max(0, min(span, i.playback_duration_ms or span))

    first_start = finished[0].started_at if finished else None
    arc = [
        {
            "t_min": round(ms_between(first_start, i.started_at) / 60000, 1),
            "bpm": i.track.bpm,
            "energy": round(i.track.energy_score, 3),
            "title": i.track.title,
            "queue_item_id": i.pk,
            "added_by_id": i.added_by_id,
            "reactions": sum((i.reaction_counts or {}).values()),
        }
        for i in finished
    ]
    energies = [a["energy"] for a in arc]
    rolling = [_mean(energies[max(0, k - 2) : k + 1]) for k in range(len(energies))]
    peak_index = int(np.argmax(rolling)) if rolling else None

    moods, genres, langs = Counter(), Counter(), Counter()
    for i in finished:
        moods.update(m for m in (i.track.mood_tags or "").split(",") if m)
        if i.track.genre:
            genres[i.track.genre] += 1
        if i.track.language:
            langs[i.track.language] += 1

    return {
        "tracks_played": sum(1 for i in finished if i.status == "PLAYED"),
        "tracks_skipped": len(vote_skipped)
        + sum(1 for i in finished if i.end_reason == "HOST_SKIP"),
        "ai_picks": sum(1 for i in finished if i.is_ai_pick),
        "total_listening_ms": listening,
        "unique_contributors": len({i.added_by_id for i in items if i.added_by_id}),
        "peak_listeners": _peak_listeners(room),
        "skip_survival_rate": round(len(completed) / (len(completed) + len(vote_skipped)), 3)
        if completed or vote_skipped
        else 1.0,
        "energy_arc": arc,
        "energy": {
            "start": round(_mean(energies[:3]), 3),
            "peak": round(max(rolling), 3) if rolling else 0.0,
            "end": round(_mean(energies[-3:]), 3),
            "peak_index": peak_index,
            "start_bpm": arc[0]["bpm"] if arc else None,
            "peak_bpm": max((a["bpm"] or 0 for a in arc), default=None) if arc else None,
        },
        "arc_shape": arc_shape(energies),
        "crowd_favourite": crowd_favourite(finished),
        "total_reactions": sum(a["reactions"] for a in arc),
        "top_moods": [m for m, _ in moods.most_common(3)],
        "top_genres": [g for g, _ in genres.most_common(3)],
        "top_languages": [lang for lang, _ in langs.most_common(3)],
        "users": user_stats(room, items),
    }


def crowd_favourite(finished: list[QueueItem]) -> dict | None:
    """The finished track with the most live reactions (earliest wins ties)."""
    best, best_total = None, 0
    for i in finished:
        n = sum((i.reaction_counts or {}).values())
        if n > best_total:
            best, best_total = i, n
    if best is None:
        return None
    return {
        "queue_item_id": best.pk,
        "title": best.track.title,
        "artist": best.track.artist,
        "reactions": dict(best.reaction_counts),
        "total": best_total,
        "is_ai_pick": best.is_ai_pick,
        "added_by_id": best.added_by_id,
    }


def user_stats(room: Room, items: list[QueueItem]) -> dict[int, dict]:
    tz = ZoneInfo(room.timezone)
    members = list(RoomMembership.objects.filter(room=room).select_related("user"))
    stats: dict[int, dict] = {
        m.user_id: {
            "user_id": m.user_id,
            "display_name": m.user.display_name,
            "joined_at": m.joined_at.isoformat(),
            "tracks_added": 0,
            "net_upvotes_received": 0,
            "upvote_efficiency": 0.0,
            "skip_votes_cast": 0,
            "skip_alignment": 0.0,
            "distinct_genres_added": 0,
            "night_adds": 0,
            "upvotes_cast": 0,
            "crates_shared": 0,
            "reactions_sent": 0,
            "messages_sent": 0,
            "vibe_requests": 0,
            "present_ms": int(m.total_present_ms),
        }
        for m in members
    }
    genres: dict[int, set[str]] = defaultdict(set)
    end_reason = {i.pk: i.end_reason for i in items}
    for i in items:
        s = stats.get(i.added_by_id)
        if s is None or i.status == "REMOVED":
            continue
        s["tracks_added"] += 1
        s["net_upvotes_received"] += i.vote_score
        if i.track.genre:
            genres[i.added_by_id].add(i.track.genre)
        if i.created_at.astimezone(tz).hour < NIGHT_END_HOUR:
            s["night_adds"] += 1
    for uid, s in stats.items():
        s["distinct_genres_added"] = len(genres[uid])
        if s["tracks_added"]:
            s["upvote_efficiency"] = round(s["net_upvotes_received"] / s["tracks_added"], 3)

    aligned: Counter = Counter()
    for user_id, item_id in SkipVote.objects.filter(queue_item__room=room).values_list(
        "user_id", "queue_item_id"
    ):
        if user_id in stats:
            stats[user_id]["skip_votes_cast"] += 1
            if end_reason.get(item_id) == "VOTE_SKIP":
                aligned[user_id] += 1
    for uid, s in stats.items():
        if s["skip_votes_cast"]:
            s["skip_alignment"] = round(aligned[uid] / s["skip_votes_cast"], 3)

    for user_id in QueueVote.objects.filter(queue_item__room=room, vote_value=1).values_list(
        "user_id", flat=True
    ):
        if user_id in stats:
            stats[user_id]["upvotes_cast"] += 1
    for user_id in RoomSharedCrate.objects.filter(room=room).values_list("shared_by_id", flat=True):
        if user_id in stats:
            stats[user_id]["crates_shared"] += 1
    for user_id in Reaction.objects.filter(queue_item__room=room).values_list("user_id", flat=True):
        if user_id in stats:
            stats[user_id]["reactions_sent"] += 1
    for user_id, vibe in ChatMessage.objects.filter(room=room, is_hidden=False).values_list(
        "user_id", "vibe"
    ):
        if user_id in stats:
            stats[user_id]["messages_sent"] += 1
            if vibe:
                stats[user_id]["vibe_requests"] += 1
    return stats
