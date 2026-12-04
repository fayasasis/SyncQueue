from django.urls import path

from apps.catalog import views

app_name = "catalog"
urlpatterns = [
    path("suggest/", views.SuggestView.as_view(), name="suggest"),
    path("search/", views.SearchView.as_view(), name="search"),
    path("tracks/<int:pk>/", views.TrackDetailView.as_view(), name="track"),
    path("playlists/<int:pk>/", views.PlaylistView.as_view(), name="playlist"),
]
