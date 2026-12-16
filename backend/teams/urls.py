from django.urls import path

from players.frontend import PlayerCard

from . import views
from .frontend import Dashboard, RemoveAssistant
from .lifecycle import LifecycleDetail, TransferDetail

urlpatterns = [
    path("coach-invitations/<uuid:lifecycle_id>", LifecycleDetail.as_view()),
    path("ownership-transfers/<uuid:lifecycle_id>", TransferDetail.as_view()),
    path("me/coach-invitations", views.IncomingInvitationsView.as_view()),
    path("me/ownership-transfers", views.IncomingTransfersView.as_view()),
    path("teams", views.TeamsView.as_view()),
    path("teams/<uuid:team_id>/players/<uuid:player_id>", PlayerCard.as_view()),
    path("teams/<uuid:team_id>/dashboard", Dashboard.as_view()),
    path("teams/<uuid:team_id>/coaches/<uuid:member_id>/remove", RemoveAssistant.as_view()),
    path("teams/<uuid:team_id>", views.TeamView.as_view()),
    path("teams/<uuid:team_id>/memberships", views.MembershipsView.as_view()),
    path("teams/<uuid:team_id>/players", views.PlayersView.as_view()),
    path("teams/<uuid:team_id>/history", views.TeamHistoryView.as_view()),
    path("teams/<uuid:team_id>/coach-invitations", views.InvitationsView.as_view()),
    path("coach-invitations/<uuid:invitation_id>/<str:action>", views.InvitationActionView.as_view()),
    path("teams/<uuid:team_id>/transfer-ownership", views.TransfersView.as_view()),
    path("ownership-transfers/<uuid:transfer_id>/<str:action>", views.TransferActionView.as_view()),
    path("teams/<uuid:team_id>/archive", views.ArchiveTeamView.as_view()),
    path("teams/<uuid:team_id>/leave", views.LeaveTeamView.as_view()),
    path("teams/<uuid:team_id>/players/<uuid:player_id>/leave", views.LeavePlayerView.as_view()),
]
