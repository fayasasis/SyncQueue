from django.contrib import admin

from apps.ai_dj.models import SessionRecap


@admin.register(SessionRecap)
class SessionRecapAdmin(admin.ModelAdmin):
    list_display = ("room", "is_final", "generated_at", "source_version")
    list_filter = ("is_final",)
    raw_id_fields = ("room",)
    readonly_fields = ("stats_json", "badges_json")
