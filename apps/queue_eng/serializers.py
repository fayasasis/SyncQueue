from rest_framework import serializers

from apps.core.timeutils import to_ms
from apps.queue_eng.models import Reaction, RoomSharedCrate


class CrateSerializer(serializers.ModelSerializer):
    shared_by = serializers.SerializerMethodField()
    created_at_ms = serializers.SerializerMethodField()
    last_shared_at_ms = serializers.SerializerMethodField()

    class Meta:
        model = RoomSharedCrate
        fields = (
            "id",
            "title",
            "shared_by",
            "track_count",
            "search_cache_id",
            "created_at_ms",
            "last_shared_at_ms",
        )
        read_only_fields = fields

    def get_shared_by(self, crate: RoomSharedCrate) -> str | None:
        return crate.shared_by.display_name if crate.shared_by_id else None

    def get_created_at_ms(self, crate: RoomSharedCrate) -> int | None:
        return to_ms(crate.created_at)

    def get_last_shared_at_ms(self, crate: RoomSharedCrate) -> int | None:
        return to_ms(crate.last_shared_at)


class EnqueueSerializer(serializers.Serializer):
    track_id = serializers.IntegerField(required=False, min_value=1)
    search_cache_id = serializers.IntegerField(required=False, min_value=1)
    crate_id = serializers.IntegerField(required=False, min_value=1)
    track_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1), required=False, max_length=50
    )

    def validate(self, attrs):
        sources = [k for k in ("track_id", "search_cache_id", "crate_id") if k in attrs]
        if len(sources) != 1:
            raise serializers.ValidationError(
                "Provide exactly one of track_id, search_cache_id or crate_id."
            )
        if "track_id" in attrs and "track_ids" in attrs:
            raise serializers.ValidationError({"track_ids": ["Not allowed with track_id."]})
        return attrs


class RejectedSerializer(serializers.Serializer):
    track_id = serializers.IntegerField()
    reason = serializers.CharField()


class EnqueueResponseSerializer(serializers.Serializer):
    accepted = serializers.ListField(child=serializers.DictField())
    rejected = RejectedSerializer(many=True)


class VoteSerializer(serializers.Serializer):
    value = serializers.ChoiceField(choices=[-1, 0, 1])


class VoteResponseSerializer(serializers.Serializer):
    vote_score = serializers.IntegerField()
    my_vote = serializers.IntegerField()


class ReactionSerializer(serializers.Serializer):
    queue_item_id = serializers.IntegerField(min_value=1)
    emoji = serializers.ChoiceField(choices=Reaction.Emoji.values)


class ReactionResponseSerializer(serializers.Serializer):
    queue_item_id = serializers.IntegerField()
    counts = serializers.DictField(child=serializers.IntegerField())
    counted = serializers.BooleanField()
