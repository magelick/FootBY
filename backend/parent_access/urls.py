from django.urls import path
from rest_framework.routers import SimpleRouter

from .api import Children, Coaches, Grants, Invitations, Notifications, PlayerGrants, Requests
from .frontend import EvidenceChoices, OwnGrants, ParentCard, ParentMedia

router = SimpleRouter(trailing_slash=False, use_regex_path=False)
router.register("access-requests", Requests, basename="access-request")
router.register("parent-access", Grants, basename="parent-access")
router.register("player-invitations", Invitations, basename="player-invitation")
router.register("me/children", Children, basename="children")
router.register("coach-search", Coaches, basename="coach-search")
router.register("access-notifications", Notifications, basename="access-notification")
urlpatterns = router.urls + [
    path("access-evidence", EvidenceChoices.as_view()),
    path("me/parent-grants", OwnGrants.as_view()),
    path("parent/players/<uuid:player_id>", ParentCard.as_view()),
    path("parent/media/<uuid:asset_id>", ParentMedia.as_view()),
    path("players/<uuid:player_id>/parent-access", PlayerGrants.as_view({"get": "list"})),
]
