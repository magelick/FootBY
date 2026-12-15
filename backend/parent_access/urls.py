from rest_framework.routers import SimpleRouter

from .api import Children, Coaches, Grants, Invitations, Notifications, Requests

router = SimpleRouter(trailing_slash=False)
router.register("access-requests", Requests, basename="access-request")
router.register("parent-access", Grants, basename="parent-access")
router.register("player-invitations", Invitations, basename="player-invitation")
router.register("me/children", Children, basename="children")
router.register("coach-search", Coaches, basename="coach-search")
router.register("access-notifications", Notifications, basename="access-notification")
urlpatterns = router.urls
