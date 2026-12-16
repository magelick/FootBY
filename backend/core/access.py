"""Live integration of BE02–06. Inputs identify resources, never authority."""

from django.utils import timezone
from rest_framework.exceptions import PermissionDenied


def processing_current(team_id, player_id, purpose):
    from players.api import active_basis
    from privacy.models import ProcessingBasis
    from privacy.services import processing_allowed

    # BE03 is the initial authority. Once BE06 records a purpose, its complete
    # history (including revoked records) takes precedence; no fallback on revoke.
    if ProcessingBasis.objects.filter(subject_id=player_id, scope_id=team_id, purpose=purpose).exists():
        return processing_allowed(player_id, team_id, purpose)
    return active_basis(team_id, player_id, purpose)


def resource_current(team_id, player_id, purpose="profile"):
    from teams.models import TeamPlayer

    return (
        TeamPlayer.objects.filter(
            team_id=team_id, player_id=player_id, team__status="active", status="active", left_at__isnull=True
        ).exists()
        and processing_current(team_id, player_id, "profile")
        and (purpose == "profile" or processing_current(team_id, player_id, purpose))
    )


def parent_policy(user, team_id, player_id, *, action, basis):
    from players.api import coach_access
    from teams.models import TeamCoach

    if not user.is_active or user.status != "active":
        raise PermissionDenied()
    if action == "request":
        if not coach_access(user, team_id):
            raise PermissionDenied()
        if player_id is None:
            return
    if action == "manage" and (
        not coach_access(user, team_id)
        or not TeamCoach.objects.filter(
            team_id=team_id, coach=user, role="primary", status="active", left_at__isnull=True
        ).exists()
    ):
        raise PermissionDenied()
    purpose = {"media": "photo", "assessments": "assessment"}.get(action, "profile")
    if not resource_current(team_id, player_id, purpose):
        raise PermissionDenied()


def assessment_context(user, team_id, player_id, *, write):
    from parent_access.services import require_access
    from players.api import coach_access
    from teams.models import Player

    if not resource_current(team_id, player_id, "assessment"):
        raise PermissionDenied()
    can_write = coach_access(user, team_id)
    if not can_write:
        if write:
            raise PermissionDenied()
        require_access(user, team_id, player_id, "assessments")
    return {"birth_date": Player.objects.get(pk=player_id).birth_date, "can_write": can_write}


class AccessDomain:
    """Privacy read adapter. Retention/erasure stays closed until policy approval."""

    def can_represent(self, user, subject_id):

        return user.is_active and (user.pk == subject_id or self._evidence(user, subject_id).exists())

    def _evidence(self, user, subject_id):
        from parent_access.models import AccessEvidence

        return (
            AccessEvidence.objects.filter(
                parent=user,
                player_id=subject_id,
                revoked_at__isnull=True,
                expires_at__gt=timezone.now(),
                verified_by__is_staff=True,
                verified_by__is_active=True,
            )
            .exclude(verification="")
            .exclude(basis="")
        )

    def authority_current(self, consent):
        return (
            self._evidence(consent.representative, consent.subject_id)
            .filter(team_id=consent.scope_id, verification=consent.authority_reference)
            .exists()
        )

    def can_view_in_role(self, user, resource_type, resource_id, role):
        from privacy.notification_access import resolve

        return bool(resolve(user, resource_type, resource_id, role))

    def can_view(self, user, resource_type, resource_id):
        from privacy.notification_access import LIFECYCLES, service_visible

        if resource_type in LIFECYCLES:
            return service_visible(user, resource_type, resource_id)
        from assessments.models import Assessment
        from parent_access.models import ParentPlayer
        from parent_access.services import require_access
        from players.api import parent_membership, visible_membership
        from teams.models import TeamCoach

        if not user.is_active:
            return False
        try:
            if resource_type == "player":
                return bool(visible_membership(user, resource_id) or parent_membership(user, resource_id))
            if resource_type == "team":
                return TeamCoach.objects.filter(
                    team_id=resource_id, coach=user, status="active", left_at__isnull=True, team__status="active"
                ).exists()
            if resource_type == "assessment":
                item = Assessment.objects.filter(pk=resource_id).first()
                if item:
                    scope = assessment_context(user, item.team_id, item.player_id, write=False)
                    return scope["can_write"] or item.status == "published"
            if resource_type == "parentplayer":
                item = ParentPlayer.objects.filter(pk=resource_id, parent=user).first()
                return bool(item and require_access(user, item.team_id, item.player_id).pk == item.pk)
        except PermissionDenied:
            return False
        return False

    def account_impact(self, user):
        from teams.models import TeamCoach

        return {
            "ready": False,
            "teams": list(TeamCoach.objects.filter(coach=user, status="active").values("team_id", "role")),
            "blocker": "Утверждённая процедура хранения/удаления не настроена",
        }

    def suspend_account(self, user):
        from teams.models import Team, TeamCoach

        now = timezone.now()
        rows = TeamCoach.objects.select_for_update().filter(coach=user, status="active")
        primary = list(rows.filter(role="primary").values_list("team_id", flat=True))
        Team.objects.filter(pk__in=primary).update(status="restricted", retention_review_required_at=now)
        rows.update(status="ended", left_at=now)
        return False

    def finalize_account(self, user, policy_version):
        return False

    def processing_changed(self, subject_id, scope_id, purpose, allowed):
        # Every read rechecks the database; no cached grant can authorize access.
        pass
