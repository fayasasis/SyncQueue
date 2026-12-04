import time

from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, extend_schema, inline_serializer
from rest_framework import serializers
from rest_framework.generics import GenericAPIView, RetrieveAPIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.catalog import suggest as suggest_service
from apps.catalog.models import SearchCache, Track
from apps.catalog.search import pipeline
from apps.catalog.search.cache import ordered_tracks
from apps.catalog.serializers import (
    PlaylistSerializer,
    SearchRequestSerializer,
    SearchResponseSerializer,
    SuggestResponseSerializer,
    TrackSerializer,
    search_payload,
)
from apps.core.exceptions import NotAMember, RoomEnded
from apps.core.openapi_examples import SEARCH_EXAMPLES
from apps.rooms.models import Room, RoomMembership
from apps.rooms.services import codes


class SuggestView(GenericAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = SuggestResponseSerializer
    throttle_scope = "suggest"

    @extend_schema(parameters=[OpenApiParameter("q", str)], responses=SuggestResponseSerializer)
    def get(self, request):
        started = time.perf_counter()
        items = suggest_service.suggest(request.query_params.get("q", ""))
        timing = getattr(request._request, "server_timing", None)
        if timing is not None:
            timing.add("suggest", (time.perf_counter() - started) * 1000)
        response = Response({"items": items})
        response["Cache-Control"] = "private, max-age=30"
        return response


class TrackDetailView(RetrieveAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = TrackSerializer
    queryset = Track.objects.all()


class PlaylistView(GenericAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = PlaylistSerializer

    @extend_schema(
        responses=inline_serializer(
            "PlaylistDetail",
            {
                "search_cache_id": serializers.IntegerField(),
                "display_title": serializers.CharField(),
                "intent": serializers.CharField(),
                "layer": serializers.CharField(),
                "facets": serializers.JSONField(),
                "tracks": TrackSerializer(many=True),
            },
        )
    )
    def get(self, request, pk):
        sc = get_object_or_404(SearchCache, pk=pk)
        data = PlaylistSerializer(sc).data
        data["tracks"] = TrackSerializer(ordered_tracks(sc.pk), many=True).data
        return Response(data)


class SearchView(GenericAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = SearchRequestSerializer
    throttle_scope = "search"

    @extend_schema(
        request=SearchRequestSerializer,
        responses=SearchResponseSerializer,
        examples=SEARCH_EXAMPLES,
    )
    def post(self, request):
        from apps.queue_eng.services import crates

        body = SearchRequestSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        room = None
        if code := body.validated_data.get("room_code"):
            room = get_object_or_404(Room, code=codes.normalize(code))
            if room.is_ended:
                raise RoomEnded()
            if not RoomMembership.objects.filter(
                room=room, user=request.user, left_at__isnull=True
            ).exists():
                raise NotAMember()

        timing = getattr(request._request, "server_timing", None)
        result = pipeline.run(body.validated_data["q"], timing=timing)
        if room is not None and result.search_cache is not None:
            crate = crates.publish(
                room,
                request.user,
                result.search_cache,
                body.validated_data["q"],
                len(result.tracks),
            )
            result.crate_id = crate.pk
        return Response(search_payload(result))
