from django.urls import path

from apps.ai_dj import views

app_name = "ai_dj"
urlpatterns = [
    path("rooms/<str:code>/recap/", views.RecapView.as_view(), name="recap"),
]
