from apps.queue_eng.models import QueueItem

# Canonical ranking (§7.7) — mirrored by the JS comparator in static/js/core/ranking.js.
RANK_ORDER = ("-is_pinned", "is_ai_pick", "-vote_score", "created_at", "id")
ACTIVE_STATUSES = (QueueItem.Status.QUEUED, QueueItem.Status.PLAYING)


def ranked_queue(room_id: int):
    return (
        QueueItem.objects.filter(room_id=room_id, status=QueueItem.Status.QUEUED)
        .select_related("track", "added_by")
        .order_by(*RANK_ORDER)
    )
