import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.db.models import Q
from django.utils import timezone


class Team(models.Model):
    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        RESTRICTED = "restricted", "Restricted"
        ARCHIVED = "archived", "Archived"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=150)
    birth_year = models.PositiveSmallIntegerField(null=True, blank=True)
    age_category = models.CharField(max_length=50, blank=True)
    logo = models.CharField(max_length=255, blank=True)
    city = models.CharField(max_length=100, blank=True)
    description = models.TextField(blank=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.ACTIVE)
    retention_review_required_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)


class TeamCoach(models.Model):
    class Role(models.TextChoices):
        PRIMARY = "primary", "Primary"
        ASSISTANT = "assistant", "Assistant"

    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        ENDED = "ended", "Ended"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    team = models.ForeignKey(Team, on_delete=models.PROTECT, related_name="coaches")
    coach = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    role = models.CharField(max_length=12, choices=Role.choices)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.ACTIVE)
    joined_at = models.DateTimeField(default=timezone.now)
    left_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = (
            models.UniqueConstraint(
                fields=["team", "role"], condition=Q(status="active"), name="unique_active_team_coach_role"
            ),
            models.UniqueConstraint(
                fields=["team", "coach"], condition=Q(status="active"), name="unique_active_team_coach"
            ),
        )


class Player(models.Model):
    # Identity and processing basis are introduced by BE-03. No public creation endpoint here.
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)


class TeamPlayerQuerySet(models.QuerySet):
    PROTECTED_FIELDS = frozenset(
        {
            "team",
            "team_id",
            "player",
            "player_id",
            "status",
            "left_at",
            "joined_at",
            "join_reason",
            "added_by",
            "added_by_id",
        }
    )

    def update(self, **kwargs):
        if self.PROTECTED_FIELDS.intersection(kwargs):
            raise ValidationError("Массовое изменение членства запрещено")
        return super().update(**kwargs)

    def bulk_update(self, objs, fields, batch_size=None):
        if self.PROTECTED_FIELDS.intersection(fields):
            raise ValidationError("Массовое изменение членства запрещено")
        return super().bulk_update(objs, fields, batch_size=batch_size)

    def bulk_create(self, objs, **kwargs):
        raise ValidationError("Массовое добавление членства запрещено")


class TeamPlayerManager(models.Manager.from_queryset(TeamPlayerQuerySet)):
    def bulk_create(self, objs, **kwargs):
        raise ValidationError("Массовое добавление членства запрещено")


class TeamPlayer(models.Model):
    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        ENDED = "ended", "Ended"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    team = models.ForeignKey(Team, on_delete=models.PROTECT, related_name="players")
    player = models.ForeignKey(Player, on_delete=models.PROTECT)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.ACTIVE)
    joined_at = models.DateTimeField(default=timezone.now)
    left_at = models.DateTimeField(null=True, blank=True)
    shirt_number = models.PositiveSmallIntegerField(null=True, blank=True)
    added_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    join_reason = models.TextField()
    objects = TeamPlayerManager()

    def save(self, *args, **kwargs):
        joining = self._state.adding
        if joining and not self.join_reason.strip():
            raise ValidationError("Причина вступления обязательна")
        with transaction.atomic():
            if joining:
                Player.objects.select_for_update().get(pk=self.player_id)
                if TeamPlayer.objects.filter(player_id=self.player_id).exclude(team_id=self.team_id).exists():
                    raise ValidationError("Перевод между командами до утверждения процедуры запрещён")
            else:
                current = TeamPlayer.objects.select_for_update().get(pk=self.pk)
                if current.team_id != self.team_id or current.player_id != self.player_id:
                    raise ValidationError("Перепривязка членства запрещена")
            super().save(*args, **kwargs)
            if joining:
                TeamEvent.objects.create(
                    team=self.team,
                    actor=self.added_by,
                    player=self.player,
                    action="player_joined",
                    reason=self.join_reason,
                )

    class Meta:
        constraints = (
            models.UniqueConstraint(
                fields=["team", "player"], condition=Q(status="active"), name="unique_active_team_player"
            ),
        )


class CoachInvitation(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        ACCEPTED = "accepted", "Accepted"
        REJECTED = "rejected", "Rejected"
        CANCELLED = "cancelled", "Cancelled"
        EXPIRED = "expired", "Expired"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    team = models.ForeignKey(Team, on_delete=models.PROTECT, related_name="invitations")
    email = models.EmailField()
    role = models.CharField(max_length=12, choices=TeamCoach.Role.choices, default=TeamCoach.Role.ASSISTANT)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = (
            models.UniqueConstraint(
                fields=["team", "email"], condition=Q(status="pending"), name="unique_pending_coach_invitation"
            ),
        )


class OwnershipTransfer(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        ACCEPTED = "accepted", "Accepted"
        REJECTED = "rejected", "Rejected"
        CANCELLED = "cancelled", "Cancelled"
        EXPIRED = "expired", "Expired"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    team = models.ForeignKey(Team, on_delete=models.PROTECT, related_name="transfers")
    recipient = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="team_transfers")
    reason = models.TextField()
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="initiated_team_transfers"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = (
            models.UniqueConstraint(
                fields=["team"], condition=Q(status="pending"), name="unique_pending_team_transfer"
            ),
        )


class TeamEvent(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    team = models.ForeignKey(Team, on_delete=models.PROTECT, related_name="events")
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    coach = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+")
    player = models.ForeignKey(Player, null=True, on_delete=models.PROTECT)
    action = models.CharField(max_length=40)
    reason = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
