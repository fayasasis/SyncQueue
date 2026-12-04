from django.urls import path

from apps.queue_eng import views

app_name = "queue_eng"
urlpatterns = [
    path("rooms/<str:code>/crates/", views.CrateListView.as_view(), name="crates"),
    path("rooms/<str:code>/crates/<int:pk>/", views.CrateDetailView.as_view(), name="crate"),
]
