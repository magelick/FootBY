import uuid

from django.conf import settings
from django.core.files.storage import FileSystemStorage
from django.db import models

from teams.models import Player, Team


class PrivateMediaStorage(FileSystemStorage):
    """Private storage interface; a production backend can replace this class."""

    def __init__(self):
        super().__init__(location=settings.PRIVATE_MEDIA_ROOT, base_url=None)

    def url(self, name):
        raise ValueError("Private files have no public URL")


private_storage = PrivateMediaStorage()


class RepresentativeVerification(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    representative = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    status = models.CharField(max_length=16, default="pending")
    verified_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    evidence_reference = models.CharField(max_length=200, blank=True)


class Consent(models.Model):
    class Status(models.TextChoices):
        GRANTED = "granted", "Granted"
        REVOKED = "revoked", "Revoked"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    purpose = models.CharField(max_length=32)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.GRANTED)
    document_version = models.CharField(max_length=32)
    granted_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="player_consents")
    verification = models.ForeignKey(RepresentativeVerification, on_delete=models.PROTECT)
    granted_at = models.DateTimeField()
    expires_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    evidence_reference = models.CharField(max_length=200)


class ProcessingBasis(models.Model):
    class Status(models.TextChoices):
        APPROVED = "approved", "Approved"
        REVOKED = "revoked", "Revoked"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    team = models.ForeignKey(Team, on_delete=models.PROTECT)
    player = models.ForeignKey(Player, on_delete=models.PROTECT, null=True, blank=True)
    purpose = models.CharField(max_length=32)
    basis_type = models.CharField(max_length=32)
    document_version = models.CharField(max_length=32)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.APPROVED)
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="player_processing_bases"
    )
    consent = models.ForeignKey(Consent, on_delete=models.PROTECT, null=True, blank=True)
    evidence_reference = models.CharField(max_length=200)
    valid_from = models.DateTimeField()
    expires_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)


class PlayerDraft(models.Model):
    class AgeGroup(models.TextChoices):
        U8 = "U8", "Under 8"
        U10 = "U10", "Under 10"
        U12 = "U12", "Under 12"
        U14 = "U14", "Under 14"
        U16 = "U16", "Under 16"
        U18 = "U18", "Under 18"

    class PositionGroup(models.TextChoices):
        GOALKEEPER = "goalkeeper", "Goalkeeper"
        DEFENDER = "defender", "Defender"
        MIDFIELDER = "midfielder", "Midfielder"
        FORWARD = "forward", "Forward"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    team = models.ForeignKey(Team, on_delete=models.PROTECT)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    age_group = models.CharField(max_length=30, choices=AgeGroup.choices, blank=True)
    position_group = models.CharField(max_length=30, choices=PositionGroup.choices, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


class FileAsset(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    player = models.ForeignKey(Player, on_delete=models.PROTECT)
    team = models.ForeignKey(Team, on_delete=models.PROTECT)
    file = models.FileField(storage=private_storage, upload_to="player-photos")
    content_type = models.CharField(max_length=30)
    size = models.PositiveIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)


class TeamLinkApproval(models.Model):
    """Operator-approved controlled link; deliberately has no public creation API."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    player = models.ForeignKey(Player, on_delete=models.PROTECT)
    source_team = models.ForeignKey(Team, on_delete=models.PROTECT, related_name="outgoing_link_approvals")
    target_team = models.ForeignKey(Team, on_delete=models.PROTECT, related_name="incoming_link_approvals")
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    evidence_reference = models.CharField(max_length=200)
    approved_at = models.DateTimeField()
    consumed_at = models.DateTimeField(null=True, blank=True)
