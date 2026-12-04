from drf_spectacular.utils import extend_schema
from rest_framework.generics import GenericAPIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.ai_dj.serializers import RecapSerializer
from apps.ai_dj.service import get_or_generate
from apps.core.exceptions import NotAMember
from apps.core.openapi_examples import RECAP_EXAMPLES
from apps.rooms.mixins import RoomContextMixin
from apps.rooms.models import RoomMembership


class RecapView(RoomContextMixin, GenericAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = RecapSerializer

    @extend_schema(responses=RecapSerializer, examples=RECAP_EXAMPLES)
    def get(self, request, code):
        room = self.get_room()
        member = self.get_membership() is not None
        past_member = (
            room.is_ended and RoomMembership.objects.filter(room=room, user=request.user).exists()
        )
        if not (member or past_member):
            raise NotAMember()
        recap, stale = get_or_generate(room)
        data = RecapSerializer(recap).data
        data["stale"] = stale
        data["room"] = {"code": room.code, "display_code": room.display_code, "name": room.name}
        mine = next((b for b in data["badges"] if b["user_id"] == request.user.pk), None)
        data["my_badge"] = mine
        return Response(data)
