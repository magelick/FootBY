"""Account suspension adapter, activated only with an operator-provided policy.

Final erasure stays fail-closed until an approved retention procedure is installed.
This adapter never deletes children, assessments or their lawful history.
"""

from django.conf import settings
from django.db import OperationalError, transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import APIException

from accounts.models import CustomUser
from core.access import AccessDomain
from parent_access.models import AccessAudit, ParentPlayer
from privacy.events import emit
from teams.models import Team, TeamCoach, TeamEvent


class AccountTransitionConflict(APIException):
    status_code = 409
    default_code = "conflict"
    default_detail = "Team or access state is changing. Refresh consequences and retry."


class AccountDomain(AccessDomain):
    def account_impact(self, user):
        policy = getattr(settings, "FOOTBY_PRIVACY_POLICY", {}) or {}
        ready = bool(policy.get("version") and 1 <= policy.get("request_days", 0) <= 365)
        rows = TeamCoach.objects.filter(coach=user, status="active").select_related("team").order_by("team_id")
        return {
            "ready": ready,
            "blocker": "" if ready else "Approved account retention policy is not configured",
            "teams": [
                {
                    "id": str(row.team_id),
                    "name": row.team.name,
                    "role": row.role,
                    "consequence": "restricted_pending_retention_review"
                    if row.role == "primary"
                    else "membership_ended",
                }
                for row in rows
            ],
            "parent_access_ends": ParentPlayer.objects.filter(parent=user, revoked_at__isnull=True).count(),
        }

    @transaction.atomic
    def suspend_account(self, user):
        # delete_account already owns the account row. Never wait for a domain
        # row: a team transaction may need that account's FK KEY SHARE at commit.
        try:
            with transaction.atomic():
                team_ids = list(
                    TeamCoach.objects.filter(coach=user, status="active")
                    .order_by("team_id")
                    .values_list("team_id", flat=True)
                )
                for team_id in team_ids:
                    team = Team.objects.select_for_update(nowait=True).get(pk=team_id)
                    member = (
                        TeamCoach.objects.select_for_update(nowait=True)
                        .filter(team=team, coach=user, status="active")
                        .first()
                    )
                    if member is None:
                        continue
                    member.status, member.left_at = "ended", timezone.now()
                    member.save(update_fields=["status", "left_at"])
                    if member.role == "primary":
                        team.status = "restricted"
                        team.retention_review_required_at = timezone.now()
                        team.save(update_fields=["status", "retention_review_required_at", "updated_at"])
                        TeamEvent.objects.create(
                            team=team,
                            actor=user,
                            action="retention_review_required",
                            reason="Account deletion requested",
                        )
                    TeamEvent.objects.create(
                        team=team, actor=user, coach=user, action="coach_left", reason="Account deletion requested"
                    )
                # Notification recipient FK locks must not wait behind a parent
                # transition that can itself be waiting for a grant held here.
                parent_ids = (
                    ParentPlayer.objects.filter(revoked_at__isnull=True)
                    .filter(Q(parent=user) | Q(granted_by=user))
                    .order_by("parent_id")
                    .values_list("parent_id", flat=True)
                    .distinct()
                )
                for parent_id in parent_ids:
                    if parent_id != user.pk:
                        CustomUser.objects.select_for_update(nowait=True).get(pk=parent_id)
                grants = (
                    ParentPlayer.objects.select_for_update(nowait=True)
                    .filter(revoked_at__isnull=True)
                    .filter(Q(parent=user) | Q(granted_by=user))
                    .order_by("pk")
                )
                for grant in grants:
                    grant.revoked_at, grant.revoked_by, grant.reason = (
                        timezone.now(),
                        user,
                        "Account deletion requested",
                    )
                    grant.save(update_fields=["revoked_at", "revoked_by", "reason"])
                    AccessAudit.objects.create(actor=user, action="revoked", resource_id=grant.pk, reason=grant.reason)
                    emit("access_revoked", user, grant, [grant.parent], resource_type="access_lifecycle")
        except OperationalError as error:
            if getattr(error.__cause__, "sqlstate", None) == "55P03":
                raise AccountTransitionConflict() from error
            raise
        return True
