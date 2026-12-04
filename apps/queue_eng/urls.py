from django.urls import path

from apps.queue_eng import views

app_name = "queue_eng"
urlpatterns = [
    path("rooms/<str:code>/crates/", views.CrateListView.as_view(), name="crates"),
    path("rooms/<str:code>/crates/<int:pk>/", views.CrateDetailView.as_view(), name="crate"),
    path("rooms/<str:code>/queue/", views.EnqueueView.as_view(), name="enqueue"),
    path("rooms/<str:code>/reactions/", views.ReactionView.as_view(), name="reactions"),
    path("queue-items/<int:pk>/", views.QueueItemView.as_view(), name="queue-item"),
    path("queue-items/<int:pk>/vote/", views.VoteView.as_view(), name="vote"),
    path("queue-items/<int:pk>/pin/", views.PinView.as_view(), name="pin"),
]
