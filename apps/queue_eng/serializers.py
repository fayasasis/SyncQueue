from rest_framework import serializers

from apps.core.timeutils import to_ms
from apps.queue_eng.models import RoomSharedCrate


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
