from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import serializers, status
from rest_framework.generics import GenericAPIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.catalog.search.cache import ordered_tracks
from apps.catalog.serializers import TrackSerializer
from apps.queue_eng.models import QueueItem, RoomSharedCrate
from apps.queue_eng.serializers import CrateSerializer
from apps.queue_eng.services import crates
from apps.rooms.mixins import RoomContextMixin
from apps.rooms.permissions import IsRoomHostOrCoDJ, IsRoomMember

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
