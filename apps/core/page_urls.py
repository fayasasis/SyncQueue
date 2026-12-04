from django.urls import path

from apps.core import page_views as v

app_name = "pages"
urlpatterns = [
    path("", v.LandingView.as_view(), name="landing"),
    path("login", v.LoginPageView.as_view(), name="login"),
    path("register", v.RegisterPageView.as_view(), name="register"),
    path("lobby", v.LobbyView.as_view(), name="lobby"),
    path("r/<str:code>", v.RoomPageView.as_view(), name="room"),
    path("r/<str:code>/recap", v.RecapPageView.as_view(), name="recap"),
    path("me/history", v.HistoryView.as_view(), name="history"),
]
