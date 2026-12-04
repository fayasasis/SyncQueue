from django.db import transaction

from apps.core.db import retry_on_deadlock
from apps.core.exceptions import SelfVote, StaleTrack
from apps.queue_eng.models import QueueItem, QueueVote
from apps.queue_eng.services.ranking import ACTIVE_STATUSES
from apps.rooms.services.events import bump
from apps.rooms.services.locking import lock_room
from apps.rooms.services.membership import get_membership


@retry_on_deadlock
def vote(item_id: int, user, value: int) -> tuple[int, int]:
    """Set-semantics vote (value ∈ {-1, 0, 1}); returns ``(vote_score, my_vote)``."""
    if value not in (-1, 0, 1):
        raise ValueError("value must be -1, 0 or 1")
    with transaction.atomic():
        room_id = QueueItem.objects.values_list("room_id", flat=True).get(pk=item_id)
        room = lock_room(room_id)  # lock order: Room → QueueItem → votes
        get_membership(room, user)
        item = QueueItem.objects.select_for_update().get(pk=item_id)
        if item.status not in ACTIVE_STATUSES:
            raise StaleTrack()
        if item.added_by_id == user.pk:
            raise SelfVote()
        existing = QueueVote.objects.filter(queue_item=item, user=user).first()
        old = existing.vote_value if existing else 0
        if value == old:
            return item.vote_score, value
        if value == 0:
            existing.delete()
        elif existing:
            existing.vote_value = value
            existing.save(update_fields=["vote_value", "updated_at"])
        else:
            QueueVote.objects.create(queue_item=item, user=user, vote_value=value)
        item.vote_score += value - old
        item.save(update_fields=["vote_score"])
        bump(room)
        return item.vote_score, value
