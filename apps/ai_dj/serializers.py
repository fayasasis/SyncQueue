from rest_framework import serializers

from apps.ai_dj.models import SessionRecap
from apps.core.timeutils import to_ms


class RecapSerializer(serializers.ModelSerializer):
    summary = serializers.CharField(source="summary_text")
    stats = serializers.JSONField(source="stats_json")
    badges = serializers.JSONField(source="badges_json")
    generated_at_ms = serializers.SerializerMethodField()

    class Meta:
        model = SessionRecap
        fields = ("summary", "stats", "badges", "generated_at_ms", "is_final")
        read_only_fields = fields

    def get_generated_at_ms(self, recap: SessionRecap) -> int | None:
        return to_ms(recap.generated_at)
