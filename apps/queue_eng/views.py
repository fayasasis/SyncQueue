from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import serializers, status
from rest_framework.generics import GenericAPIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.catalog.search.cache import ordered_tracks
from apps.catalog.serializers import TrackSerializer
from apps.core.openapi_examples import ENQUEUE_EXAMPLES
from apps.queue_eng.models import QueueItem, RoomSharedCrate
from apps.queue_eng.serializers import (
    CrateSerializer,
    EnqueueResponseSerializer,
    EnqueueSerializer,
    ReactionResponseSerializer,
    ReactionSerializer,
    VoteResponseSerializer,
    VoteSerializer,
)
from apps.queue_eng.services import crates, moderation, reactions, voting
from apps.queue_eng.services.enqueue import enqueue
from apps.rooms.mixins import RoomContextMixin
from apps.rooms.permissions import IsRoomHostOrCoDJ, IsRoomMember
from apps.rooms.services.snapshot import track_dict

MAX_CRATES = 20
ACTIVE_STATUSES = (QueueItem.Status.QUEUED, QueueItem.Status.PLAYING)


def in_queue_track_ids(room) -> set[int]:
    return set(
        QueueItem.objects.filter(room=room, status__in=ACTIVE_STATUSES).values_list(
            "track_id", flat=True
        )
    )


class CrateListView(RoomContextMixin, GenericAPIView):
    permission_classes = [IsAuthenticated, IsRoomMember]
    serializer_class = CrateSerializer

    @extend_schema(operation_id="rooms_crates_list", responses=CrateSerializer(many=True))
    def get(self, request, code):
        rows = (
            RoomSharedCrate.objects.filter(room=self.get_room())
            .select_related("shared_by")
            .order_by("-last_shared_at")[:MAX_CRATES]
        )
        return Response({"results": CrateSerializer(rows, many=True).data})


class CrateDetailView(RoomContextMixin, GenericAPIView):
    serializer_class = CrateSerializer

    def get_permissions(self):
        role = IsRoomHostOrCoDJ if self.request.method == "DELETE" else IsRoomMember
        return [IsAuthenticated(), role()]

    @extend_schema(
        responses=inline_serializer(
            "CrateDetail",
            {
                "crate": CrateSerializer(),
                "tracks": serializers.ListField(child=serializers.DictField()),
            },
        )
    )
    def get(self, request, code, pk):
        room = self.get_room()
        crate = get_object_or_404(
            RoomSharedCrate.objects.select_related("shared_by"), room=room, pk=pk
        )
        queued = in_queue_track_ids(room)
        tracks = TrackSerializer(ordered_tracks(crate.search_cache_id), many=True).data
        for track in tracks:
            track["in_queue"] = track["id"] in queued
        return Response({"crate": CrateSerializer(crate).data, "tracks": tracks})

    @extend_schema(responses={204: None})
    def delete(self, request, code, pk):
        if not crates.delete(self.get_room(), pk):
            return Response(
                {"error": {"code": "NOT_FOUND", "message": "Crate not found.", "details": {}}},
                status=status.HTTP_404_NOT_FOUND,
            )
        return Response(status=status.HTTP_204_NO_CONTENT)


class EnqueueView(RoomContextMixin, GenericAPIView):
    permission_classes = [IsAuthenticated, IsRoomMember]
    serializer_class = EnqueueSerializer

    @extend_schema(
        request=EnqueueSerializer, responses=EnqueueResponseSerializer, examples=ENQUEUE_EXAMPLES
    )
    def post(self, request, code):
        body = EnqueueSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        data = body.validated_data
        room = self.get_room()
        if "track_id" in data:
            ids, bulk = [data["track_id"]], False
        else:
            if "crate_id" in data:
                crate = get_object_or_404(RoomSharedCrate, pk=data["crate_id"], room=room)
                sc_id = crate.search_cache_id
            else:
                sc_id = data["search_cache_id"]
            ids = [t.pk for t in ordered_tracks(sc_id)]
            if "track_ids" in data:
                wanted = set(data["track_ids"])
                ids = [i for i in ids if i in wanted]
            ids, bulk = ids[:50], True
        result = enqueue(room, request.user, ids, bulk=bulk)
        payload = {
            "accepted": [
                {"queue_item_id": item.pk, "track": track_dict(item.track)}
                for item in result.accepted
            ],
            "rejected": [{"track_id": tid, "reason": reason} for tid, reason in result.rejected],
        }
        return Response(payload, status=status.HTTP_200_OK if bulk else status.HTTP_201_CREATED)


class QueueItemView(GenericAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = VoteSerializer

    @extend_schema(request=None, responses={204: None})
    def delete(self, request, pk):
        get_object_or_404(QueueItem, pk=pk)
        moderation.remove(pk, request.user)
        return Response(status=status.HTTP_204_NO_CONTENT)


class VoteView(GenericAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = VoteSerializer
    throttle_scope = "vote"

    @extend_schema(request=VoteSerializer, responses=VoteResponseSerializer)
    def post(self, request, pk):
        body = VoteSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        get_object_or_404(QueueItem, pk=pk)
        score, mine = voting.vote(pk, request.user, body.validated_data["value"])
        return Response({"vote_score": score, "my_vote": mine})


class PinView(GenericAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = VoteResponseSerializer

    @extend_schema(
        request=None,
        responses=inline_serializer("PinResponse", {"is_pinned": serializers.BooleanField()}),
    )
    def post(self, request, pk):
        get_object_or_404(QueueItem, pk=pk)
        return Response({"is_pinned": moderation.set_pinned(pk, request.user, True).is_pinned})

    @extend_schema(
        request=None,
        responses=inline_serializer("UnpinResponse", {"is_pinned": serializers.BooleanField()}),
    )
    def delete(self, request, pk):
        get_object_or_404(QueueItem, pk=pk)
        return Response({"is_pinned": moderation.set_pinned(pk, request.user, False).is_pinned})


class ReactionView(RoomContextMixin, GenericAPIView):
    permission_classes = [IsAuthenticated, IsRoomMember]
    serializer_class = ReactionSerializer
    throttle_scope = "react"

    @extend_schema(request=ReactionSerializer, responses=ReactionResponseSerializer)
    def post(self, request, code):
        body = ReactionSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        result = reactions.react(
            self.get_room(),
            request.user,
            body.validated_data["queue_item_id"],
            body.validated_data["emoji"],
        )
        return Response(result)
