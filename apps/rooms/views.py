from datetime import timedelta

from django.db.models import Count, OuterRef, Q, Subquery
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.generics import GenericAPIView, ListAPIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle

from apps.accounts.serializers import EmptySerializer
from apps.core.exceptions import RoomEnded
from apps.core.openapi_examples import SKIP_EXAMPLES, STATE_EXAMPLES
from apps.core.pagination import CursorById
from apps.core.timeutils import now
from apps.rooms.mixins import RoomContextMixin
from apps.rooms.models import Room, RoomEvent, RoomMembership
from apps.rooms.permissions import IsRoomHost, IsRoomMember
from apps.rooms.serializers import (
    ChatHistorySerializer,
    ChatMessageSerializer,
    ChatSendSerializer,
    EventSerializer,
    MemberSerializer,
    PlaybackSerializer,
    RoleSerializer,
    RoomCreateSerializer,
    RoomSerializer,
    RoomSettingsSerializer,
    SkipStatusSerializer,
    SkipVoteSerializer,
)
from apps.rooms.services import chat, lifecycle, membership, playback, skip, snapshot
from apps.rooms.services.membership import active_cutoff

LOBBY_WINDOW = timedelta(hours=2)


def _with_active_count(qs):
    return qs.annotate(
        active_count=Count(
            "memberships",
            filter=Q(
                memberships__left_at__isnull=True,
                memberships__last_seen_at__gte=active_cutoff(),
            ),
        )
    )


class RoomListCreateView(GenericAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = RoomCreateSerializer

    def get_throttles(self):
        self.throttle_scope = "create_room" if self.request.method == "POST" else None
        return [ScopedRateThrottle()] if self.throttle_scope else []

    @extend_schema(
        parameters=[OpenApiParameter("scope", str, enum=["public", "mine"])],
        responses=RoomSerializer(many=True),
    )
    def get(self, request):
        scope = request.query_params.get("scope", "public")
        qs = Room.objects.select_related("host")
        if scope == "mine":
            role = RoomMembership.objects.filter(room=OuterRef("pk"), user=request.user)
            qs = (
                qs.filter(memberships__user=request.user)
                .annotate(my_role=Subquery(role.values("role")[:1]))
                .order_by("-last_activity_at")
            )
        else:
            qs = qs.filter(is_public=True, last_activity_at__gte=now() - LOBBY_WINDOW).exclude(
                state=Room.State.ENDED
            )
            qs = qs.order_by("-last_activity_at")
        rooms = list(_with_active_count(qs)[:50])
        return Response({"results": RoomSerializer(rooms, many=True).data})

    @extend_schema(request=RoomCreateSerializer, responses={201: RoomSerializer})
    def post(self, request):
        serializer = RoomCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        room = lifecycle.create_room(request.user, **serializer.validated_data)
        data = RoomSerializer(room, context={"my_role": RoomMembership.Role.HOST}).data
        return Response(data, status=status.HTTP_201_CREATED)


class RoomDetailView(RoomContextMixin, GenericAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = RoomSerializer

    def get(self, request, code):
        room = self.get_room()
        m = self.get_membership()
        return Response(RoomSerializer(room, context={"my_role": m.role if m else None}).data)


class JoinView(RoomContextMixin, GenericAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = EmptySerializer
    throttle_scope = "join"

    @extend_schema(request=None, responses=RoomSerializer)
    def post(self, request, code):
        room = self.get_room()
        if room.is_ended:
            raise RoomEnded()
        m = membership.join(room, request.user)
        room.refresh_from_db()
        return Response(RoomSerializer(room, context={"my_role": m.role}).data)


class LeaveView(RoomContextMixin, GenericAPIView):
    permission_classes = [IsAuthenticated, IsRoomMember]
    serializer_class = EmptySerializer

    @extend_schema(request=None, responses={204: None})
    def post(self, request, code):
        membership.leave(self.get_room(), request.user)
        return Response(status=status.HTTP_204_NO_CONTENT)


class MembersView(RoomContextMixin, GenericAPIView):
    permission_classes = [IsAuthenticated, IsRoomMember]
    serializer_class = MemberSerializer

    def get(self, request, code):
        members = (
            RoomMembership.objects.filter(room=self.get_room(), left_at__isnull=True)
            .select_related("user")
            .order_by("joined_at")
        )
        return Response({"results": MemberSerializer(members, many=True).data})


class MemberRoleView(RoomContextMixin, GenericAPIView):
    permission_classes = [IsAuthenticated, IsRoomHost]
    serializer_class = RoleSerializer

    @extend_schema(request=RoleSerializer, responses=MemberSerializer)
    def patch(self, request, code, user_id):
        serializer = RoleSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        target = lifecycle.change_role(
            self.get_room(), request.user, user_id, serializer.validated_data["role"]
        )
        return Response(MemberSerializer(target).data)


class SettingsView(RoomContextMixin, GenericAPIView):
    permission_classes = [IsAuthenticated, IsRoomHost]
    serializer_class = RoomSettingsSerializer

    @extend_schema(request=RoomSettingsSerializer, responses=RoomSerializer)
    def patch(self, request, code):
        serializer = RoomSettingsSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        room = lifecycle.update_settings(self.get_room(), request.user, serializer.validated_data)
        return Response(RoomSerializer(room, context={"my_role": "HOST"}).data)


class EndView(RoomContextMixin, GenericAPIView):
    permission_classes = [IsAuthenticated, IsRoomHost]
    serializer_class = EmptySerializer

    @extend_schema(request=None, responses=RoomSerializer)
    def post(self, request, code):
        room = lifecycle.end_room(self.get_room(), request.user)
        return Response(RoomSerializer(room, context={"my_role": "HOST"}).data)


class EventsView(RoomContextMixin, ListAPIView):
    permission_classes = [IsAuthenticated, IsRoomMember]
    serializer_class = EventSerializer
    pagination_class = CursorById

    @extend_schema(parameters=[OpenApiParameter("after_id", int)])
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    def get_queryset(self):
        return RoomEvent.objects.filter(room=self.get_room()).select_related("actor")


def _int_param(request, name: str) -> int | None:
    raw = request.query_params.get(name)
    if raw in (None, ""):
        return None
    try:
        return max(int(raw), 0)
    except ValueError as exc:
        from rest_framework.exceptions import ValidationError

        raise ValidationError({name: ["Must be an integer."]}) from exc


class StateView(GenericAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = EmptySerializer
    throttle_scope = "state"

    @extend_schema(
        description=(
            "Single polling endpoint: heartbeat + lazy advance + versioned delta. Send the "
            "`version` and `last_event_id` from the previous response as `v` and `e`."
        ),
        parameters=[OpenApiParameter("v", int), OpenApiParameter("e", int)],
        responses={200: OpenApiTypes.OBJECT},
        examples=STATE_EXAMPLES,
    )
    def get(self, request, code):
        data = snapshot.state(
            code, request.user, _int_param(request, "v"), _int_param(request, "e")
        )
        response = Response(data)
        response["Cache-Control"] = "no-store"
        return response


class PlaybackView(RoomContextMixin, GenericAPIView):
    permission_classes = [IsAuthenticated, IsRoomHost]
    serializer_class = PlaybackSerializer

    @extend_schema(request=PlaybackSerializer, responses={200: OpenApiTypes.OBJECT})
    def post(self, request, code):
        body = PlaybackSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        room = self.get_room()
        playback.control(
            room,
            request.user,
            body.validated_data["action"],
            position_ms=body.validated_data.get("position_ms"),
            queue_item_id=body.validated_data.get("queue_item_id"),
        )
        fresh = Room.objects.select_related(
            "current_queue_item__track", "current_queue_item__added_by"
        ).get(pk=room.pk)
        return Response(
            {"version": fresh.state_version, "playback": snapshot.playback_block(fresh)}
        )


class SkipVoteView(RoomContextMixin, GenericAPIView):
    permission_classes = [IsAuthenticated, IsRoomMember]
    serializer_class = SkipVoteSerializer
    throttle_scope = "skip"

    @extend_schema(
        request=SkipVoteSerializer, responses=SkipStatusSerializer, examples=SKIP_EXAMPLES
    )
    def post(self, request, code):
        body = SkipVoteSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        return Response(
            skip.cast(self.get_room(), request.user, body.validated_data["queue_item_id"])
        )

    @extend_schema(request=SkipVoteSerializer, responses=SkipStatusSerializer)
    def delete(self, request, code):
        body = SkipVoteSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        return Response(
            skip.retract(self.get_room(), request.user, body.validated_data["queue_item_id"])
        )


class ChatView(RoomContextMixin, GenericAPIView):
    permission_classes = [IsAuthenticated, IsRoomMember]
    serializer_class = ChatSendSerializer

    def get_throttles(self):
        self.throttle_scope = "chat" if self.request.method == "POST" else None
        return [ScopedRateThrottle()] if self.throttle_scope else []

    @extend_schema(
        parameters=[OpenApiParameter("before_id", int)],
        responses=ChatHistorySerializer,
        description="The latest 50 visible messages, oldest first. New ones arrive as CHAT events.",
    )
    def get(self, request, code):
        before = _int_param(request, "before_id")
        return Response({"results": chat.history(self.get_room(), before)})

    @extend_schema(
        request=ChatSendSerializer,
        responses={201: ChatMessageSerializer},
        description=(
            "Send a message (max 280 characters). Messages addressed to the DJ "
            '("@dj more punjabi party", "@dj slow it down") steer Auto-DJ for 15 minutes.'
        ),
    )
    def post(self, request, code):
        body = ChatSendSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        message = chat.send(self.get_room(), request.user, body.validated_data["body"])
        return Response(chat.message_dict(message), status=status.HTTP_201_CREATED)


class ChatMessageView(RoomContextMixin, GenericAPIView):
    permission_classes = [IsAuthenticated, IsRoomMember]
    serializer_class = EmptySerializer

    @extend_schema(request=None, responses={204: None})
    def delete(self, request, code, message_id):
        chat.hide(self.get_room(), request.user, message_id)
        return Response(status=status.HTTP_204_NO_CONTENT)
