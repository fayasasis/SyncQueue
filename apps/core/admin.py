from django.contrib import admin

from apps.core.models import ApiRateBucket


@admin.register(ApiRateBucket)
class ApiRateBucketAdmin(admin.ModelAdmin):
    list_display = ("key", "tokens", "capacity", "refill_per_s", "day", "day_count", "day_limit")
    search_fields = ("key",)
