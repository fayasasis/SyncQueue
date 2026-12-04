from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.generic import View

from apps.rooms.services import codes


def _user_context(request) -> dict:
    user = request.user
    if not user.is_authenticated:
        return {"me": None}
    return {
        "me": {
            "id": user.pk,
            "username": user.username,
            "display_name": user.display_name,
            "avatar_color": user.avatar_color,
        }
    }


@method_decorator(ensure_csrf_cookie, name="dispatch")
class PageView(View):
    template = ""
    page = ""
    login_required = False

    def get(self, request, **kwargs):
        return render(
            request,
            self.template,
            {"page": self.page, "page_data": {**_user_context(request), **kwargs}},
        )


class LandingView(PageView):
    template = "landing.html"
    page = "landing"


class AuthPageView(PageView):
    page = "auth"

    def get(self, request, **kwargs):
        if request.user.is_authenticated:
            return redirect(_safe_next(request) or "/lobby")
        return super().get(request, mode=self.mode, next=_safe_next(request) or "/lobby")


class LoginPageView(AuthPageView):
    template = "auth/login.html"
    mode = "login"


class RegisterPageView(AuthPageView):
    template = "auth/register.html"
    mode = "register"


@method_decorator(login_required, name="dispatch")
class LobbyView(PageView):
    template = "lobby.html"
    page = "lobby"


@method_decorator(login_required, name="dispatch")
class RoomPageView(PageView):
    template = "room.html"
    page = "room"

    def get(self, request, code):
        canonical = codes.normalize(code)
        if canonical != code:
            return redirect(_with_query(request, f"/r/{canonical}"), permanent=False)
        return super().get(request, code=canonical, display_code=codes.display(canonical))


@method_decorator(login_required, name="dispatch")
class RecapPageView(PageView):
    template = "recap.html"
    page = "recap"

    def get(self, request, code):
        canonical = codes.normalize(code)
        if canonical != code:
            return redirect(_with_query(request, f"/r/{canonical}/recap"), permanent=False)
        return super().get(request, code=canonical, display_code=codes.display(canonical))


@method_decorator(login_required, name="dispatch")
class HistoryView(PageView):
    template = "history.html"
    page = "history"


def _safe_next(request) -> str | None:
    from django.utils.http import url_has_allowed_host_and_scheme

    target = request.GET.get("next")
    if target and url_has_allowed_host_and_scheme(
        target, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return target
    return None


def _with_query(request, path: str) -> str:
    query = request.GET.urlencode()
    return f"{path}?{query}" if query else path
