import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models


class Record(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        abstract = True


class CoachDirectory(models.Model):
    """Only explicitly approved adult, discoverable coach profiles are listed."""

    coach = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, primary_key=True)
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    listed = models.BooleanField(default=False)


class AccessEvidence(Record):
    """Operator record, never writable through the public API.

    Opaque team/player/basis identifiers are resolved against BE02/03 by policy.
    Email verification is NOT representative verification.
    """

    parent = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    team_id = models.UUIDField()
    player_id = models.UUIDField()
    verification = models.CharField(max_length=200)
    basis = models.CharField(max_length=200)
    scope = models.JSONField(default=list)
    verified_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    expires_at = models.DateTimeField()
    revoked_at = models.DateTimeField(null=True, blank=True)

    def clean(self):
        super().clean()
        original = type(self).objects.filter(pk=self.pk).first()
        if original:
            immutable = (
                "parent_id",
                "team_id",
                "player_id",
                "verification",
                "basis",
                "scope",
                "verified_by_id",
                "expires_at",
            )
            if any(getattr(original, field) != getattr(self, field) for field in immutable):
                raise ValidationError("Подтверждение неизменно; создайте новую запись оператора")
            if original.revoked_at and self.revoked_at != original.revoked_at:
                raise ValidationError("Отозванное подтверждение нельзя восстановить")

    def save(self, *args, **kwargs):
        self.clean()
        return super().save(*args, **kwargs)


class PlayerAccessRequest(Record):
    class Status(models.TextChoices):
        PENDING = "pending"
        APPROVED = "approved"
        REJECTED = "rejected"
        CANCELLED = "cancelled"
        EXPIRED = "expired"

    parent = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    target_coach = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    team_id = models.UUIDField(null=True, blank=True)
    player_id = models.UUIDField(null=True, blank=True)
    message = models.CharField(max_length=1000, blank=True)
    decision_reason = models.CharField(max_length=40, blank=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    expires_at = models.DateTimeField()
    resolved_at = models.DateTimeField(null=True)
    resolved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+")


class ParentPlayer(Record):
    parent = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    team_id = models.UUIDField()
    player_id = models.UUIDField()
    evidence = models.ForeignKey(AccessEvidence, on_delete=models.PROTECT)
    scope = models.JSONField(default=list)
    verification = models.CharField(max_length=200)
    basis = models.CharField(max_length=200)
    granted_at = models.DateTimeField()
    granted_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    revoked_at = models.DateTimeField(null=True)
    revoked_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+")
    reason = models.CharField(max_length=500, blank=True)

    class Meta:
        constraints = (
            models.UniqueConstraint(
                fields=["parent", "team_id", "player_id"],
                condition=models.Q(revoked_at__isnull=True),
                name="one_active_parent_context",
            ),
        )


class PlayerInvitation(Record):
    parent = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    target_email = models.EmailField()
    evidence = models.ForeignKey(AccessEvidence, on_delete=models.PROTECT)
    invited_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    digest = models.CharField(max_length=64, unique=True)
    expires_at = models.DateTimeField()
    status = models.CharField(max_length=12, choices=PlayerAccessRequest.Status.choices, default="pending")
    resolved_at = models.DateTimeField(null=True)


class AccessNotification(Record):
    recipient = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    grant = models.ForeignKey(ParentPlayer, on_delete=models.PROTECT)
    event_key = models.CharField(max_length=120)

    class Meta:
        constraints = (models.UniqueConstraint(fields=["recipient", "event_key"], name="one_access_notification"),)


class AccessAudit(Record):
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    action = models.CharField(max_length=30)
    resource_id = models.UUIDField()
    reason = models.CharField(max_length=500, blank=True)
