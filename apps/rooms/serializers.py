import zoneinfo
from functools import cache

from rest_framework import serializers

from apps.core.timeutils import to_ms
from apps.rooms.models import Room, RoomEvent, RoomMembership


@cache
def _timezones() -> frozenset[str]:
    return frozenset(zoneinfo.available_timezones())


class StrictSerializer(serializers.Serializer):
    """Rejects unknown keys so typos never silently no-op."""

    def to_internal_value(self, data):
        if isinstance(data, dict):
            unknown = set(data) - set(self.fields)
            if unknown:
                raise serializers.ValidationError({k: ["Unknown field."] for k in sorted(unknown)})
        return super().to_internal_value(data)


class RoomSettingsFields(StrictSerializer):
    name = serializers.CharField(max_length=80, min_length=1, trim_whitespace=True)
    is_public = serializers.BooleanField()
    skip_threshold_pct = serializers.IntegerField(min_value=1, max_value=100)
    max_tracks_per_user = serializers.IntegerField(min_value=1, max_value=50)
    auto_dj_enabled = serializers.BooleanField()
    autoplay_on_first_add = serializers.BooleanField()
    timezone = serializers.CharField(max_length=64)

    def validate_timezone(self, value: str) -> str:
        if value not in _timezones():
            raise serializers.ValidationError("Unknown IANA timezone.")
        return value


class RoomCreateSerializer(RoomSettingsFields):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name, field in self.fields.items():
            field.required = name == "name"


class RoomSettingsSerializer(RoomSettingsFields):
    def __init__(self, *args, **kwargs):
        kwargs["partial"] = True
        super().__init__(*args, **kwargs)

    def validate(self, attrs):
        if not attrs:
            raise serializers.ValidationError("Provide at least one setting to update.")
        return attrs


def room_settings(room: Room) -> dict:
    return {
        "skip_threshold_pct": room.skip_threshold_pct,
        "max_tracks_per_user": room.max_tracks_per_user,
        "auto_dj_enabled": room.auto_dj_enabled,
        "autoplay_on_first_add": room.autoplay_on_first_add,
        "is_public": room.is_public,
        "timezone": room.timezone,
    }


class RoomSerializer(serializers.ModelSerializer):
    display_code = serializers.CharField(read_only=True)
    host = serializers.SerializerMethodField()
    active_count = serializers.SerializerMethodField()
    settings = serializers.SerializerMethodField()
    created_at_ms = serializers.SerializerMethodField()
    my_role = serializers.SerializerMethodField()

    class Meta:
        model = Room
        fields = (
            "code",
            "display_code",
            "name",
            "state",
            "host",
            "active_count",
            "settings",
            "created_at_ms",
            "my_role",
        )
        read_only_fields = fields

    def get_host(self, room: Room) -> dict:
        return {"id": room.host_id, "display_name": room.host.display_name}

    def get_active_count(self, room: Room) -> int:
        value = getattr(room, "active_count", None)
        if value is None:
            from apps.rooms.services.membership import active_count

            value = active_count(room.pk)
        return value

    def get_settings(self, room: Room) -> dict:
        return room_settings(room)

    def get_created_at_ms(self, room: Room) -> int | None:
        return to_ms(room.created_at)

    def get_my_role(self, room: Room) -> str | None:
        return getattr(room, "my_role", None) or self.context.get("my_role")


class MemberSerializer(serializers.ModelSerializer):
    user_id = serializers.IntegerField(read_only=True)
    display_name = serializers.CharField(source="user.display_name", read_only=True)
    avatar_color = serializers.CharField(source="user.avatar_color", read_only=True)
    active = serializers.SerializerMethodField()

    class Meta:
        model = RoomMembership
        fields = ("user_id", "display_name", "avatar_color", "role", "active")
        read_only_fields = fields

    def get_active(self, membership: RoomMembership) -> bool:
        from apps.rooms.services.membership import is_active

        return is_active(membership)


class RoleSerializer(StrictSerializer):
    role = serializers.ChoiceField(choices=RoomMembership.Role.choices)


class EventSerializer(serializers.ModelSerializer):
    actor = serializers.SerializerMethodField()
    at_ms = serializers.SerializerMethodField()

    class Meta:
        model = RoomEvent
        fields = ("id", "type", "actor", "actor_id", "payload", "at_ms")
        read_only_fields = fields

    def get_actor(self, event: RoomEvent) -> str | None:
        return event.actor.display_name if event.actor_id else None

    def get_at_ms(self, event: RoomEvent) -> int | None:
        return to_ms(event.created_at)


class PlaybackSerializer(StrictSerializer):
    action = serializers.ChoiceField(choices=["play", "pause", "seek", "skip"])
    position_ms = serializers.IntegerField(required=False, min_value=0)
    queue_item_id = serializers.IntegerField(required=False, min_value=1)


class SkipVoteSerializer(StrictSerializer):
    queue_item_id = serializers.IntegerField(min_value=1)


class SkipStatusSerializer(serializers.Serializer):
    queue_item_id = serializers.IntegerField(allow_null=True)
    votes = serializers.IntegerField()
    needed = serializers.IntegerField()
    pct = serializers.IntegerField()
    active_listeners = serializers.IntegerField()
    i_voted = serializers.BooleanField()
    advanced = serializers.BooleanField()


class ChatSendSerializer(serializers.Serializer):
    body = serializers.CharField(max_length=2000, trim_whitespace=True, allow_blank=True)


class ChatMessageSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    user_id = serializers.IntegerField()
    display_name = serializers.CharField()
    avatar_color = serializers.CharField()
    body = serializers.CharField()
    vibe = serializers.JSONField(allow_null=True)
    vibe_text = serializers.CharField(allow_blank=True)
    at_ms = serializers.IntegerField()


class ChatHistorySerializer(serializers.Serializer):
    results = ChatMessageSerializer(many=True)
