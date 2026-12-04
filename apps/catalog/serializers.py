from django.conf import settings
from rest_framework import serializers

from apps.catalog.models import SearchCache, Track


def playable_preview(track: Track) -> str | None:
    if track.source == Track.Source.ITUNES and not settings.SYNCQ["ITUNES_ENABLED"]:
        return None
    return track.preview_url


def artwork(track: Track) -> str:
    return track.artwork_url if settings.SYNCQ["PROVIDER_ARTWORK_ENABLED"] else ""


class TrackSerializer(serializers.ModelSerializer):
    energy = serializers.FloatField(source="energy_score", read_only=True)
    mood_tags = serializers.SerializerMethodField()
    artwork_url = serializers.SerializerMethodField()
    preview_url = serializers.SerializerMethodField()
    has_full_stream = serializers.BooleanField(read_only=True)

    class Meta:
        model = Track
        fields = (
            "id",
            "title",
            "artist",
            "album",
            "genre",
            "language",
            "release_year",
            "explicit",
            "artwork_url",
            "preview_url",
            "duration_ms",
            "bpm",
            "energy",
            "mood_tags",
            "source",
            "has_full_stream",
        )
        read_only_fields = fields

    def get_mood_tags(self, track: Track) -> list[str]:
        return [m for m in (track.mood_tags or "").split(",") if m]

    def get_artwork_url(self, track: Track) -> str:
        return artwork(track)

    def get_preview_url(self, track: Track) -> str | None:
        return playable_preview(track)


class SuggestItemSerializer(serializers.Serializer):
    type = serializers.ChoiceField(choices=["track", "playlist", "keyword"])
    label = serializers.CharField()
    sublabel = serializers.CharField(required=False)
    track_id = serializers.IntegerField(required=False)
    search_cache_id = serializers.IntegerField(required=False)


class SuggestResponseSerializer(serializers.Serializer):
    items = SuggestItemSerializer(many=True)


class PlaylistSerializer(serializers.ModelSerializer):
    search_cache_id = serializers.IntegerField(source="pk", read_only=True)
    intent = serializers.CharField(source="intent_type", read_only=True)
    layer = serializers.CharField(source="layer_used", read_only=True)
    facets = serializers.JSONField(source="parsed_json", read_only=True)

    class Meta:
        model = SearchCache
        fields = ("search_cache_id", "display_title", "intent", "layer", "facets")
        read_only_fields = fields
