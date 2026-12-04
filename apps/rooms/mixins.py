from django.shortcuts import get_object_or_404

from apps.rooms.models import Room, RoomMembership
from apps.rooms.services import codes


class RoomContextMixin:
    """Resolves the room from the ``code`` URL kwarg once and caches room + membership."""

    def get_room(self) -> Room:
        request = self.request
        if not hasattr(request, "_room"):
            request._room = get_object_or_404(Room, code=codes.normalize(self.kwargs["code"]))
            request._membership = (
                RoomMembership.objects.filter(
                    room=request._room, user=request.user, left_at__isnull=True
                ).first()
                if request.user.is_authenticated
                else None
            )
        return request._room

    def get_membership(self) -> RoomMembership | None:
        self.get_room()
        return self.request._membership
