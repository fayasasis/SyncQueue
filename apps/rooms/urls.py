from django.urls import path

from apps.rooms import views

app_name = "rooms"
urlpatterns = [
    path("", views.RoomListCreateView.as_view(), name="list"),
    path("<str:code>/", views.RoomDetailView.as_view(), name="detail"),
    path("<str:code>/join/", views.JoinView.as_view(), name="join"),
    path("<str:code>/leave/", views.LeaveView.as_view(), name="leave"),
    path("<str:code>/members/", views.MembersView.as_view(), name="members"),
    path(
        "<str:code>/members/<int:user_id>/role/",
        views.MemberRoleView.as_view(),
        name="member-role",
    ),
    path("<str:code>/settings/", views.SettingsView.as_view(), name="settings"),
    path("<str:code>/end/", views.EndView.as_view(), name="end"),
    path("<str:code>/events/", views.EventsView.as_view(), name="events"),
    path("<str:code>/state/", views.StateView.as_view(), name="state"),
    path("<str:code>/playback/", views.PlaybackView.as_view(), name="playback"),
    path("<str:code>/skip-vote/", views.SkipVoteView.as_view(), name="skip-vote"),
    path("<str:code>/chat/", views.ChatView.as_view(), name="chat"),
    path("<str:code>/chat/<int:message_id>/", views.ChatMessageView.as_view(), name="chat-message"),
]
