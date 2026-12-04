from django.contrib import admin

from apps.queue_eng.models import QueueItem
from apps.rooms.models import Room, RoomEvent, RoomMembership


class MembershipInline(admin.TabularInline):
    model = RoomMembership
    extra = 0
    raw_id_fields = ("user",)
    readonly_fields = ("joined_at", "last_seen_at", "left_at", "total_present_ms")


class RecentQueueInline(admin.TabularInline):
    model = QueueItem
    extra = 0
    raw_id_fields = ("track", "added_by")
    fields = ("track", "status", "vote_score", "is_pinned", "is_ai_pick", "added_by")
    readonly_fields = fields
    show_change_link = True

    def get_queryset(self, request):
        return super().get_queryset(request).order_by("-created_at")


@admin.register(Room)
class RoomAdmin(admin.ModelAdmin):
    list_display = (
        "code",
        "name",
        "host",
        "state",
        "is_public",
        "state_version",
        "last_activity_at",
    )
    list_filter = ("state", "is_public", "auto_dj_enabled")
    search_fields = ("code", "name", "host__username")
    raw_id_fields = ("host", "current_queue_item")
    readonly_fields = ("state_version", "created_at", "last_activity_at")
    inlines = (MembershipInline, RecentQueueInline)


@admin.register(RoomMembership)
class RoomMembershipAdmin(admin.ModelAdmin):
    list_display = ("room", "user", "role", "last_seen_at", "left_at")
    list_filter = ("role",)
    search_fields = ("room__code", "user__username")
    raw_id_fields = ("room", "user")


@admin.register(RoomEvent)
class RoomEventAdmin(admin.ModelAdmin):
    list_display = ("id", "room", "type", "actor", "created_at")
    list_filter = ("type",)
    search_fields = ("room__code",)
    raw_id_fields = ("room", "actor")
    readonly_fields = ("payload",)
