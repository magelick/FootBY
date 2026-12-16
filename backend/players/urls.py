from django.urls import path

from . import api
from .frontend import AvailableBases, DraftDetail, ScopedPhotoUpload

urlpatterns = [
    path("teams/<uuid:team_id>/player-bases", AvailableBases.as_view()),
    path("teams/<uuid:team_id>/players/<uuid:player_id>/photo", ScopedPhotoUpload.as_view()),
    path("player-drafts/<uuid:draft_id>", DraftDetail.as_view()),
    path("players", api.PlayersView.as_view()),
    path("players/<uuid:player_id>", api.PlayerView.as_view()),
    path("players/<uuid:player_id>/photo", api.PhotoUploadView.as_view()),
    path("player-drafts", api.DraftsView.as_view()),
    path("media/<uuid:asset_id>", api.MediaView.as_view()),
]
