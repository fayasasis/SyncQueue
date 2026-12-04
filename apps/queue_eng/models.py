from django.conf import settings
from django.db import models


class QueueItem(models.Model):
    class Status(models.TextChoices):
        QUEUED = "QUEUED"
        PLAYING = "PLAYING"
        PLAYED = "PLAYED"
        SKIPPED = "SKIPPED"
        REMOVED = "REMOVED"

    class EndReason(models.TextChoices):
        COMPLETED = "COMPLETED"
        VOTE_SKIP = "VOTE_SKIP"
        HOST_SKIP = "HOST_SKIP"
        REMOVED = "REMOVED"

    class PlaybackSource(models.TextChoices):
        AUDIUS_STREAM = "AUDIUS_STREAM"
        YOUTUBE = "YOUTUBE"
        ITUNES_PREVIEW = "ITUNES_PREVIEW"

    room = models.ForeignKey("rooms.Room", on_delete=models.CASCADE, related_name="queue_items")
    track = models.ForeignKey("catalog.Track", on_delete=models.PROTECT, related_name="+")
    added_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.QUEUED)
    vote_score = models.IntegerField(default=0)
    is_pinned = models.BooleanField(default=False)
    is_ai_pick = models.BooleanField(default=False)
    playback_source = models.CharField(  # noqa: DJ001 - NULL until promotion (?6.8)
        max_length=16, choices=PlaybackSource.choices, null=True, blank=True
    )
    playback_duration_ms = models.IntegerField(null=True, blank=True)
    started_at = models.DateTimeField(null=True, blank=True)
    ended_at = models.DateTimeField(null=True, blank=True)
    end_reason = models.CharField(  # noqa: DJ001 - NULL while active (?6.8)
        max_length=12, choices=EndReason.choices, null=True, blank=True
    )
    # Distinct reacting users per emoji, maintained under the item lock so polls and
    # Auto-DJ read it without another query.
    reaction_counts = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(
                fields=["room", "status", "-is_pinned", "is_ai_pick", "-vote_score", "created_at"],
                name="idx_queue_rank",
            ),
            models.Index(fields=["room", "status", "added_by"], name="idx_queue_owner"),
            models.Index(fields=["room", "started_at"], name="idx_queue_history"),
        ]

    def __str__(self) -> str:
        return f"QueueItem {self.pk} ({self.status})"


class QueueVote(models.Model):
    queue_item = models.ForeignKey(QueueItem, on_delete=models.CASCADE, related_name="votes")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    vote_value = models.SmallIntegerField()
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["queue_item", "user"], name="uq_queue_vote"),
            models.CheckConstraint(
                condition=models.Q(vote_value__in=[-1, 1]), name="ck_vote_value"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.user_id}:{self.vote_value:+d}@{self.queue_item_id}"


class SkipVote(models.Model):
    queue_item = models.ForeignKey(QueueItem, on_delete=models.CASCADE, related_name="skip_votes")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["queue_item", "user"], name="uq_skip_vote")]

    def __str__(self) -> str:
        return f"skip {self.user_id}@{self.queue_item_id}"


class Reaction(models.Model):
    class Emoji(models.TextChoices):
        FIRE = "FIRE", "🔥"
        LOVE = "LOVE", "❤️"
        DANCE = "DANCE", "💃"
        CHILL = "CHILL", "😌"
        WOW = "WOW", "🤯"

    queue_item = models.ForeignKey(QueueItem, on_delete=models.CASCADE, related_name="reactions")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    emoji = models.CharField(max_length=8, choices=Emoji.choices)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["queue_item", "user", "emoji"], name="uq_reaction")
        ]

    def __str__(self) -> str:
        return f"{self.emoji} {self.user_id}@{self.queue_item_id}"


class RoomSharedCrate(models.Model):
    room = models.ForeignKey("rooms.Room", on_delete=models.CASCADE, related_name="crates")
    shared_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    search_cache = models.ForeignKey(
        "catalog.SearchCache", on_delete=models.PROTECT, related_name="crates"
    )
    title = models.CharField(max_length=120)
    track_count = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    last_shared_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["room", "search_cache"], name="uq_room_crate")
        ]
        indexes = [models.Index(fields=["room", "last_shared_at"], name="idx_crate_recent")]

    def __str__(self) -> str:
        return self.title
