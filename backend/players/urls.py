from django.urls import path

from . import api

urlpatterns = [
    path("players", api.PlayersView.as_view()),
    path("players/<uuid:player_id>", api.PlayerView.as_view()),
    path("players/<uuid:player_id>/photo", api.PhotoUploadView.as_view()),
    path("player-drafts", api.DraftsView.as_view()),
    path("media/<uuid:asset_id>", api.MediaView.as_view()),
]
