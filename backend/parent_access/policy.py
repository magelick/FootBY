"""BE02/03 boundary; every call rechecks current processing authority.

Configure FOOTBY_PARENT_ACCESS_POLICY with a callable(user, team_id, player_id,
*, action, basis). It must verify team status, membership for manage/request,
player membership and current legal basis/purpose for every action. Raise
PermissionDenied on failure. No HTTP assertion is accepted as evidence.
"""

from django.conf import settings
from django.utils.module_loading import import_string
from rest_framework.exceptions import PermissionDenied


def deny(user, team_id, player_id, *, action, basis):
    raise PermissionDenied("BE02/03 policy is not connected")


def check(user, team_id, player_id, *, action, basis=""):
    import_string(getattr(settings, "FOOTBY_PARENT_ACCESS_POLICY", "parent_access.policy.deny"))(
        user, team_id, player_id, action=action, basis=basis
    )
