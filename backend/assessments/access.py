"""BE-02/03/05 integration boundary. No user-supplied scope grants permission."""

from django.conf import settings
from django.utils.module_loading import import_string
from rest_framework.exceptions import PermissionDenied


def deny_context(user, team_id, player_id, *, write):
    raise PermissionDenied("Контекст команды, игрока и прав доступа ещё не подключён")


def context(user, team_id, player_id, *, write=False):
    """Adapter must recheck active membership, processing purpose and parent grant.

    Returns {birth_date: date, can_write: bool}. Birth date comes from BE-03,
    never the request. Parent readers MUST have can_write=False. Revocation,
    expired basis and restricted teams must fail here on every request.
    """
    resolver = import_string(getattr(settings, "FOOTBY_ASSESSMENT_CONTEXT", "assessments.access.deny_context"))
    result = resolver(user, team_id, player_id, write=write)
    if write and not result.get("can_write", False):
        raise PermissionDenied()
    return result
