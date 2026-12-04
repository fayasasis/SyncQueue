from django.contrib.auth import authenticate, login, logout
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect, ensure_csrf_cookie
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import User
from apps.accounts.serializers import (
    EmptySerializer,
    LoginSerializer,
    ProfileUpdateSerializer,
    RegisterSerializer,
    UserDetailSerializer,
)
from apps.accounts.services import create_user


@method_decorator(ensure_csrf_cookie, name="dispatch")
class CsrfView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    serializer_class = EmptySerializer

    def get(self, request):
        return Response({})


@method_decorator(csrf_protect, name="dispatch")
class RegisterView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    serializer_class = RegisterSerializer

    def post(self, request):
        serializer = self.serializer_class(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = create_user(**serializer.validated_data)
        login(request, user)
        return Response(
            {"user": UserDetailSerializer(user).data},
            status=status.HTTP_201_CREATED,
        )


@method_decorator(csrf_protect, name="dispatch")
class LoginView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    serializer_class = LoginSerializer
    throttle_scope = "login"

    def post(self, request):
        serializer = self.serializer_class(data=request.data)
        serializer.is_valid(raise_exception=True)
        identifier = serializer.validated_data["username_or_email"]
        if "@" in identifier:
            identifier = (
                User.objects.filter(email__iexact=identifier)
                .values_list("username", flat=True)
                .first()
                or identifier
            )
        user = authenticate(
            request,
            username=identifier,
            password=serializer.validated_data["password"],
        )
        if user is None:
            raise ValidationError({"non_field_errors": ["Invalid username/email or password."]})
        login(request, user)
        return Response({"user": UserDetailSerializer(user).data})


class LogoutView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = EmptySerializer

    def post(self, request):
        logout(request)
        return Response(status=status.HTTP_204_NO_CONTENT)


class MeView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = ProfileUpdateSerializer

    def get(self, request):
        return Response(UserDetailSerializer(request.user).data)

    def patch(self, request):
        serializer = self.serializer_class(data=request.data)
        serializer.is_valid(raise_exception=True)
        for field, value in serializer.validated_data.items():
            setattr(request.user, field, value)
        request.user.save(update_fields=[*serializer.validated_data, "display_name"])
        return Response(UserDetailSerializer(request.user).data)


class SessionsView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = EmptySerializer

    def get(self, request):
        from apps.ai_dj.models import SessionRecap
        from apps.core.timeutils import to_ms
        from apps.rooms.models import RoomMembership

        try:
            page = max(int(request.query_params.get("page", 1)), 1)
        except ValueError:
            page = 1
        size = 20
        rows = list(
            RoomMembership.objects.filter(user=request.user)
            .select_related("room")
            .order_by("-joined_at")[(page - 1) * size : page * size + 1]
        )
        recaps = {
            r.room_id: r
            for r in SessionRecap.objects.filter(room_id__in=[m.room_id for m in rows[:size]])
        }
        results = []
        for m in rows[:size]:
            recap = recaps.get(m.room_id)
            badge = None
            if recap:
                badge = next(
                    (b for b in recap.badges_json if b["user_id"] == request.user.pk), None
                )
            results.append(
                {
                    "room_code": m.room.code,
                    "display_code": m.room.display_code,
                    "room_name": m.room.name,
                    "role": m.role,
                    "state": m.room.state,
                    "joined_at_ms": to_ms(m.joined_at),
                    "ended_at_ms": to_ms(m.room.ended_at),
                    "my_badge": badge,
                    "recap_available": recap is not None,
                }
            )
        return Response({"results": results, "next_page": page + 1 if len(rows) > size else None})
