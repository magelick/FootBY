from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from teams.models import TeamCoach, TeamPlayer

from .api import active_basis
from .models import TeamLinkApproval


@transaction.atomic
def link_player_to_team(approval_id, actor):
    """Internal operator action, only after the external procedure approves the link."""
    approval = TeamLinkApproval.objects.select_for_update().get(id=approval_id)
    if not actor.is_staff or approval.approved_by_id != actor.id:
        raise PermissionDenied
    if approval.consumed_at is not None or approval.source_team_id == approval.target_team_id:
        raise ValidationError("Недействительное разрешение")
    if not TeamCoach.objects.filter(team_id=approval.target_team_id, status="active", left_at__isnull=True).exists():
        raise ValidationError("У целевой команды нет тренера")
    if not TeamPlayer.objects.filter(team_id=approval.source_team_id, player_id=approval.player_id).exists():
        raise ValidationError("Исходное членство отсутствует")
    if not active_basis(approval.target_team_id, approval.player_id, "profile"):
        raise ValidationError("Основание целевой команды отсутствует")
    if TeamPlayer.objects.filter(
        team_id=approval.target_team_id, player_id=approval.player_id, status="active", left_at__isnull=True
    ).exists():
        raise ValidationError("Уже состоит в команде")
    membership = TeamPlayer.objects.create(
        team_id=approval.target_team_id,
        player_id=approval.player_id,
        added_by=actor,
        join_reason="Подтверждённое межкомандное членство",
        link_approval=approval,
    )
    approval.consumed_at = timezone.now()
    approval.save(update_fields=["consumed_at"])
    return membership
