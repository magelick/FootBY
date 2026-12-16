from datetime import timedelta

from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from accounts.models import UserRole
from accounts.views import Conflict
from privacy.events import email_recipients, emit

from .models import CoachInvitation, OwnershipTransfer, Team, TeamCoach, TeamEvent, TeamPlayer


def require_coach_role(user):
    if (
        not user.is_active
        or user.status != "active"
        or not UserRole.objects.filter(user=user, role=UserRole.Role.COACH).exists()
    ):
        raise PermissionDenied("Требуется роль тренера")


def membership(team, user, *, primary=False):
    require_coach_role(user)
    member = TeamCoach.objects.filter(
        team=team, coach=user, status=TeamCoach.Status.ACTIVE, left_at__isnull=True
    ).first()
    if not member or (primary and member.role != TeamCoach.Role.PRIMARY):
        raise PermissionDenied("Нет прав в этой команде")
    return member


def lock_team(team_id):
    return Team.objects.select_for_update().get(pk=team_id)


@transaction.atomic
def create_team(user, data):
    require_coach_role(user)
    team = Team.objects.create(**data)
    TeamCoach.objects.create(team=team, coach=user, role=TeamCoach.Role.PRIMARY)
    TeamEvent.objects.create(team=team, actor=user, coach=user, action="coach_joined", reason="Создание команды")
    return team


@transaction.atomic
def invite(team_id, user, email):
    team = lock_team(team_id)
    membership(team, user, primary=True)
    if team.status != Team.Status.ACTIVE:
        raise Conflict("Команда ограничена")
    email = email.strip().lower()
    if TeamCoach.objects.filter(team=team, coach__email__iexact=email, status="active").exists():
        raise Conflict("Тренер уже в команде")
    if TeamCoach.objects.filter(team=team, role=TeamCoach.Role.ASSISTANT, status="active").exists():
        raise Conflict("Место второго тренера занято")
    existing = CoachInvitation.objects.filter(team=team, email__iexact=email, status="pending").first()
    if existing:
        if existing.expires_at > timezone.now():
            emit("coach_invitation_created", user, existing, email_recipients(existing.email))
            return existing
        existing.status = CoachInvitation.Status.EXPIRED
        existing.resolved_at = timezone.now()
        existing.save(update_fields=["status", "resolved_at"])
        emit("coach_invitation_expired", None, existing, [existing.created_by, *email_recipients(existing.email)])
    try:
        row = CoachInvitation.objects.create(
            team=team, email=email, created_by=user, expires_at=timezone.now() + timedelta(days=7)
        )
        emit("coach_invitation_created", user, row, email_recipients(email))
        return row
    except IntegrityError as exc:
        raise Conflict("Приглашение уже существует") from exc


@transaction.atomic
def resolve_invitation(invitation_id, user, action):
    # Lock the shared team before inspecting the invitation or membership slots.
    invite_row = CoachInvitation.objects.select_related("team").get(pk=invitation_id)
    team = lock_team(invite_row.team_id)
    row = CoachInvitation.objects.select_for_update().get(pk=invitation_id)
    if row.status != CoachInvitation.Status.PENDING:
        raise Conflict("Приглашение уже обработано")
    if row.expires_at <= timezone.now():
        row.status = CoachInvitation.Status.EXPIRED
        row.resolved_at = timezone.now()
        row.save(update_fields=["status", "resolved_at"])
        emit("coach_invitation_expired", None, row, [row.created_by, *email_recipients(row.email)])
        return row
    if action == "cancel":
        membership(team, user, primary=True)
        row.status = CoachInvitation.Status.CANCELLED
    else:
        if user.email.lower() != row.email.lower():
            raise PermissionDenied("Приглашение адресовано другому пользователю")
        if action == "accept":
            require_coach_role(user)
            if (
                not row.created_by.roles.filter(role="coach").exists()
                or not TeamCoach.objects.filter(
                    team=team,
                    coach=row.created_by,
                    role="primary",
                    status="active",
                    left_at__isnull=True,
                    coach__is_active=True,
                    coach__status="active",
                ).exists()
            ):
                raise Conflict("Полномочия отправителя изменились")
            if (
                team.status != Team.Status.ACTIVE
                or TeamCoach.objects.filter(team=team, role="assistant", status="active").exists()
            ):
                raise Conflict("Место второго тренера недоступно")
            if TeamCoach.objects.filter(team=team, coach=user, status="active").exists():
                raise Conflict("Тренер уже в команде")
            TeamCoach.objects.create(team=team, coach=user, role=TeamCoach.Role.ASSISTANT)
            TeamEvent.objects.create(
                team=team, actor=user, coach=user, action="coach_joined", reason="Приглашение принято"
            )
            row.status = CoachInvitation.Status.ACCEPTED
        elif action == "reject":
            row.status = CoachInvitation.Status.REJECTED
        else:
            raise ValidationError("Недопустимое действие")
    row.resolved_at = timezone.now()
    row.save(update_fields=["status", "resolved_at"])
    emit(f"coach_invitation_{row.status}", user, row, [row.created_by, *email_recipients(row.email)])
    return row


@transaction.atomic
def create_transfer(team_id, user, recipient, reason):
    team = lock_team(team_id)
    membership(team, user, primary=True)
    if (
        team.status != Team.Status.ACTIVE
        or not TeamCoach.objects.filter(team=team, coach=recipient, role="assistant", status="active").exists()
    ):
        raise Conflict("Получатель должен быть действующим вторым тренером")
    if OwnershipTransfer.objects.filter(team=team, status="pending", expires_at__gt=timezone.now()).exists():
        raise Conflict("Передача уже ожидает решения")
    for old in OwnershipTransfer.objects.filter(team=team, status="pending", expires_at__lte=timezone.now()):
        old.status, old.resolved_at = "expired", timezone.now()
        old.save(update_fields=["status", "resolved_at"])
        emit("ownership_transfer_expired", None, old, [old.created_by, old.recipient])
    row = OwnershipTransfer.objects.create(
        team=team, recipient=recipient, created_by=user, expires_at=timezone.now() + timedelta(days=7), reason=reason
    )
    emit("ownership_transfer_created", user, row, [recipient])
    return row


@transaction.atomic
def resolve_transfer(transfer_id, user, action):
    require_coach_role(user)
    transfer_row = OwnershipTransfer.objects.get(pk=transfer_id)
    team = lock_team(transfer_row.team_id)
    row = OwnershipTransfer.objects.select_for_update().get(pk=transfer_id)
    if row.status != "pending":
        raise Conflict("Передача уже обработана")
    if row.expires_at <= timezone.now():
        row.status = "expired"
        row.resolved_at = timezone.now()
        row.save(update_fields=["status", "resolved_at"])
        emit("ownership_transfer_expired", None, row, [row.created_by, row.recipient])
        return row
    if action == "cancel":
        membership(team, user, primary=True)
        row.status = "cancelled"
    elif user != row.recipient:
        raise PermissionDenied("Передача адресована другому тренеру")
    elif action == "reject":
        row.status = "rejected"
    elif action == "accept":
        old = TeamCoach.objects.get(team=team, role="primary", status="active")
        new = TeamCoach.objects.filter(team=team, coach=user, role="assistant", status="active").first()
        if (
            not new
            or old.coach_id != row.created_by_id
            or team.status != "active"
            or not old.coach.is_active
            or old.coach.status != "active"
            or not UserRole.objects.filter(user=old.coach, role="coach").exists()
        ):
            raise Conflict("Состав тренеров изменился")
        now = timezone.now()
        TeamCoach.objects.filter(pk__in=[old.pk, new.pk]).update(status="ended", left_at=now)
        TeamCoach.objects.create(team=team, coach=user, role="primary")
        TeamCoach.objects.create(team=team, coach=old.coach, role="assistant")
        TeamEvent.objects.create(team=team, actor=user, coach=user, action="ownership_received", reason=row.reason)
        TeamEvent.objects.create(
            team=team, actor=user, coach=old.coach, action="ownership_transferred", reason=row.reason
        )
        row.status = "accepted"
    else:
        raise ValidationError("Недопустимое действие")
    row.resolved_at = timezone.now()
    row.save(update_fields=["status", "resolved_at"])
    emit(f"ownership_transfer_{row.status}", user, row, [row.created_by, row.recipient])
    return row


@transaction.atomic
def leave_team(team_id, user, reason):
    team = lock_team(team_id)
    member = membership(team, user)
    member.status = "ended"
    member.left_at = timezone.now()
    member.save(update_fields=["status", "left_at"])
    if member.role == "primary":
        team.status = Team.Status.RESTRICTED
        team.retention_review_required_at = timezone.now()
        team.save(update_fields=["status", "retention_review_required_at", "updated_at"])
        TeamEvent.objects.create(
            team=team, actor=user, action="retention_review_required", reason="Последний главный тренер покинул команду"
        )
    TeamEvent.objects.create(team=team, actor=user, coach=user, action="coach_left", reason=reason)


@transaction.atomic
def leave_player(team_id, player_id, user, reason):
    team = lock_team(team_id)
    membership(team, user)
    if team.status != Team.Status.ACTIVE:
        raise Conflict("Команда ограничена")
    row = TeamPlayer.objects.filter(team=team, player_id=player_id, status="active").first()
    if not row:
        raise ValidationError("Игрок не состоит в команде")
    row.status = "ended"
    row.left_at = timezone.now()
    row.save(update_fields=["status", "left_at"])
    TeamEvent.objects.create(team=team, actor=user, player_id=player_id, action="player_left", reason=reason)


@transaction.atomic
def archive_team(team_id, user, reason):
    team = lock_team(team_id)
    membership(team, user, primary=True)
    if team.status != Team.Status.ACTIVE:
        raise Conflict("Команда уже ограничена")
    team.status = Team.Status.ARCHIVED
    team.save(update_fields=["status", "updated_at"])
    TeamEvent.objects.create(team=team, actor=user, action="team_archived", reason=reason)
