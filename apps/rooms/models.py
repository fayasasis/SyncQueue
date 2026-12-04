from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models


class Room(models.Model):
    class State(models.TextChoices):
        IDLE = "IDLE"
        PLAYING = "PLAYING"
        PAUSED = "PAUSED"
        ENDED = "ENDED"

    code = models.CharField(max_length=8, unique=True)
    name = models.CharField(max_length=80)
    host = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="hosted_rooms"
    )
    is_public = models.BooleanField(default=True)
    state = models.CharField(max_length=8, choices=State.choices, default=State.IDLE)
    current_queue_item = models.ForeignKey(
        "queue_eng.QueueItem",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    track_started_at = models.DateTimeField(null=True, blank=True)
    paused_offset_ms = models.PositiveIntegerField(default=0)
    skip_threshold_pct = models.PositiveSmallIntegerField(
        default=60, validators=[MinValueValidator(1), MaxValueValidator(100)]
    )
    max_tracks_per_user = models.PositiveSmallIntegerField(
        default=5, validators=[MinValueValidator(1), MaxValueValidator(50)]
    )
    auto_dj_enabled = models.BooleanField(default=True)
    autoplay_on_first_add = models.BooleanField(default=True)
    timezone = models.CharField(max_length=64, default="Asia/Kolkata")
    state_version = models.PositiveBigIntegerField(default=0)
    # Latest chat "@dj" requests [{id, at_ms, vibe}], newest first; read by Auto-DJ without a
    # query because the room row is already loaded for every pick.
    dj_requests = models.JSONField(default=list, blank=True)
    last_activity_at = models.DateTimeField(auto_now_add=True)
    created_at = models.DateTimeField(auto_now_add=True)
    ended_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [
            models.Index(fields=["code", "state"], name="idx_room_code_state"),
            models.Index(fields=["is_public", "state", "last_activity_at"], name="idx_room_lobby"),
        ]

    def __str__(self) -> str:
        return f"{self.display_code} {self.name}"

    @property
    def display_code(self) -> str:
        return f"{self.code[:3]}-{self.code[3:]}"

    @property
    def is_ended(self) -> bool:
        return self.state == self.State.ENDED


class RoomMembership(models.Model):
    class Role(models.TextChoices):
        HOST = "HOST"
        CO_DJ = "CO_DJ"
        LISTENER = "LISTENER"

    room = models.ForeignKey(Room, on_delete=models.CASCADE, related_name="memberships")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="memberships"
    )
    role = models.CharField(max_length=8, choices=Role.choices, default=Role.LISTENER)
    joined_at = models.DateTimeField(auto_now_add=True)
    last_seen_at = models.DateTimeField()
    left_at = models.DateTimeField(null=True, blank=True)
    total_present_ms = models.BigIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["room", "user"], name="uq_room_member")]
        indexes = [models.Index(fields=["room", "last_seen_at"], name="idx_member_presence")]

    def __str__(self) -> str:
        return f"{self.user_id}@{self.room_id} ({self.role})"


class RoomEvent(models.Model):
    class Type(models.TextChoices):
        JOINED = "JOINED"
        LEFT = "LEFT"
        SEARCHED = "SEARCHED"
        QUEUED = "QUEUED"
        BULK_QUEUED = "BULK_QUEUED"
        REMOVED = "REMOVED"
        PINNED = "PINNED"
        SKIP_VOTED = "SKIP_VOTED"
        SKIPPED = "SKIPPED"
        TRACK_STARTED = "TRACK_STARTED"
        AUTO_DJ_PICK = "AUTO_DJ_PICK"
        ROLE_CHANGED = "ROLE_CHANGED"
        SETTINGS_CHANGED = "SETTINGS_CHANGED"
        PLAYBACK = "PLAYBACK"
        ROOM_ENDED = "ROOM_ENDED"
        REACTION = "REACTION"
        CHAT = "CHAT"
        CHAT_HIDDEN = "CHAT_HIDDEN"

    room = models.ForeignKey(Room, on_delete=models.CASCADE, related_name="events")
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    type = models.CharField(max_length=16, choices=Type.choices)
    payload = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["room", "id"], name="idx_event_room_id")]

    def __str__(self) -> str:
        return f"{self.type}@{self.room_id}"


class ChatMessage(models.Model):
    MAX_LENGTH = 280

    room = models.ForeignKey(Room, on_delete=models.CASCADE, related_name="chat_messages")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="chat_messages"
    )
    body = models.CharField(max_length=MAX_LENGTH)
    # Parsed "@dj ..." request (moods, genres, languages, energy); NULL for plain chat.
    vibe = models.JSONField(null=True, blank=True)
    is_hidden = models.BooleanField(default=False)
    hidden_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["room", "id"], name="idx_chat_room_id")]

    def __str__(self) -> str:
        return f"{self.user_id}@{self.room_id}: {self.body[:30]}"
