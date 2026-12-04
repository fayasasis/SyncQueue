from rest_framework.permissions import BasePermission

from apps.core.exceptions import ForbiddenRole, NotAMember
from apps.rooms.models import RoomMembership

MODERATOR_ROLES = (RoomMembership.Role.HOST, RoomMembership.Role.CO_DJ)


def _membership(request, view):
    if hasattr(view, "get_membership"):
        return view.get_membership()
    return getattr(request, "_membership", None)


class IsRoomMember(BasePermission):
    def has_permission(self, request, view):
        if _membership(request, view) is None:
            raise NotAMember()
        return True


class IsRoomHostOrCoDJ(IsRoomMember):
    def has_permission(self, request, view):
        super().has_permission(request, view)
        if _membership(request, view).role not in MODERATOR_ROLES:
            raise ForbiddenRole()
        return True


class IsRoomHost(IsRoomMember):
    def has_permission(self, request, view):
        super().has_permission(request, view)
        if _membership(request, view).role != RoomMembership.Role.HOST:
            raise ForbiddenRole()
        return True


def is_moderator(membership: RoomMembership | None) -> bool:
    return membership is not None and membership.role in MODERATOR_ROLES
