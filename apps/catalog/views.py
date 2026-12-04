import time

from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, extend_schema, inline_serializer
from rest_framework import serializers
from rest_framework.generics import GenericAPIView, RetrieveAPIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.catalog import suggest as suggest_service
from apps.catalog.models import SearchCache, Track
from apps.catalog.search.cache import ordered_tracks
from apps.catalog.serializers import (
    PlaylistSerializer,
    SuggestResponseSerializer,
    TrackSerializer,
)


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
