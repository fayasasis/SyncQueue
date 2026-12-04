from django.contrib import admin

from apps.queue_eng.models import QueueItem, QueueVote, RoomSharedCrate, SkipVote


@admin.register(QueueItem)
class QueueItemAdmin(admin.ModelAdmin):
    list_display = ("id", "room", "track", "status", "vote_score", "is_pinned", "is_ai_pick")
    list_filter = ("status", "is_pinned", "is_ai_pick", "playback_source")
    search_fields = ("room__code", "track__title")
    raw_id_fields = ("room", "track", "added_by")


@admin.register(QueueVote)
class QueueVoteAdmin(admin.ModelAdmin):
    list_display = ("queue_item", "user", "vote_value", "updated_at")
    raw_id_fields = ("queue_item", "user")


@admin.register(SkipVote)
class SkipVoteAdmin(admin.ModelAdmin):
    list_display = ("queue_item", "user", "created_at")
    raw_id_fields = ("queue_item", "user")


@admin.register(RoomSharedCrate)
class RoomSharedCrateAdmin(admin.ModelAdmin):
    list_display = ("title", "room", "shared_by", "track_count", "last_shared_at")
    search_fields = ("title", "room__code")
    raw_id_fields = ("room", "shared_by", "search_cache")
