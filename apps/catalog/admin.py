from django.contrib import admin

from apps.catalog.models import SearchCache, SearchCacheTrack, Track


@admin.register(Track)
class TrackAdmin(admin.ModelAdmin):
    list_display = ("title", "artist", "source", "genre", "language", "bpm", "energy_score")
    list_filter = ("source", "language", "feature_source", "explicit")
    search_fields = ("title", "artist", "album", "external_id")
    readonly_fields = ("feature_vec", "created_at")


class SearchCacheTrackInline(admin.TabularInline):
    model = SearchCacheTrack
    extra = 0
    raw_id_fields = ("track",)


@admin.register(SearchCache)
class SearchCacheAdmin(admin.ModelAdmin):
    list_display = ("display_title", "intent_type", "layer_used", "hit_count", "expires_at")
    list_filter = ("intent_type", "layer_used")
    search_fields = ("normalized_key", "sample_query", "display_title")
    readonly_fields = ("parsed_json", "created_at")
    inlines = (SearchCacheTrackInline,)
