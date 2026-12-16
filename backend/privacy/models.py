import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone


class Record(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        abstract = True


class Consent(Record):
    # A consent is evidence, never a parent access grant.
    representative = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    subject_id = models.UUIDField()
    scope_id = models.UUIDField()
    purpose = models.CharField(max_length=80)
    document_version = models.CharField(max_length=80)
    authority_reference = models.CharField(max_length=80)
    review_at = models.DateTimeField()  # Includes age/authority transitions.
    status = models.CharField(max_length=16, default="active", choices=[("active", "Active"), ("revoked", "Revoked")])
    revoked_at = models.DateTimeField(null=True)


class ProcessingBasis(Record):
    subject_id = models.UUIDField()
    scope_id = models.UUIDField()
    purpose = models.CharField(max_length=80)
    kind = models.CharField(max_length=16, choices=[("consent", "Consent"), ("other", "Other approved basis")])
    document_version = models.CharField(max_length=80)
    reference = models.CharField(max_length=80)
    consent = models.ForeignKey(Consent, on_delete=models.PROTECT, null=True)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    valid_until = models.DateTimeField()
    review_at = models.DateTimeField()
    revoked_at = models.DateTimeField(null=True)


class DataSubjectRequest(Record):
    requester = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="subject_requests")
    subject_id = models.UUIDField()
    kind = models.CharField(
        max_length=16,
        choices=[("access", "Access"), ("rectify", "Rectify"), ("erase", "Erase"), ("stop", "Stop processing")],
    )
    details = models.CharField(max_length=2000, blank=True)
    policy_version = models.CharField(max_length=80)
    due_at = models.DateTimeField()
    status = models.CharField(
        max_length=16, default="pending", choices=[("pending", "Pending"), ("resolved", "Resolved")]
    )
    resolved_at = models.DateTimeField(null=True)
    resolved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, related_name="resolved_requests"
    )
    result = models.CharField(max_length=500, blank=True)


class AccountDeletionRequest(Record):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    status = models.CharField(max_length=24, default="retention_review")
    due_at = models.DateTimeField()
    policy_version = models.CharField(max_length=80)
    domain_applied = models.BooleanField(default=False)
    completed_at = models.DateTimeField(null=True)
    completed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, related_name="completed_deletions"
    )
    result = models.CharField(max_length=500, blank=True)


class AuditLog(Record):
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True)
    action = models.CharField(max_length=48)
    resource_type = models.CharField(max_length=40)
    resource_id = models.UUIDField()
    outcome = models.CharField(max_length=16, default="success")

    # No arbitrary request bodies, names, email, tokens or free text.
    class Meta:
        default_permissions = ("view",)


class Notification(Record):
    recipient = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    type = models.CharField(max_length=40)
    event_key = models.UUIDField()
    resource_type = models.CharField(max_length=40)
    resource_id = models.UUIDField()
    safe_payload = models.JSONField(default=dict)
    read_at = models.DateTimeField(null=True)
    email_requested = models.BooleanField(default=False)
    email_delivered_at = models.DateTimeField(null=True)

    class Meta:
        constraints = (models.UniqueConstraint(fields=["recipient", "event_key"], name="unique_recipient_event"),)


class InformationDocument(Record):
    """Versioned operator text; never generated or approved by a public client."""

    purpose = models.CharField(max_length=80)
    version = models.CharField(max_length=80)
    title = models.CharField(max_length=240)
    body = models.TextField()
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    approved_at = models.DateTimeField()
    review_at = models.DateTimeField()
    acceptance_enabled = models.BooleanField(default=False)

    class Meta:
        constraints = (
            models.UniqueConstraint(fields=["purpose", "version"], name="unique_information_document_version"),
        )

    def clean(self):
        super().clean()
        original = type(self).objects.filter(pk=self.pk).first()
        immutable = ("purpose", "version", "title", "body", "approved_by_id", "approved_at", "review_at")
        if original and any(getattr(original, k) != getattr(self, k) for k in immutable):
            raise ValidationError("Версия документа неизменна; создайте новую версию")
        if not self.approved_by_id or not self.approved_at or not self.review_at:
            return  # full_clean validates required fields; admin sets approval on save.
        if not original and (
            not self.title.strip()
            or not self.body.strip()
            or not self.approved_by.is_active
            or not self.approved_by.is_staff
            or not self.approved_by.has_perm("privacy.add_informationdocument")
            or self.approved_at > timezone.now()
            or self.review_at <= self.approved_at
        ):
            raise ValidationError("Требуется действительное одобрение оператора и срок перепроверки")

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)
