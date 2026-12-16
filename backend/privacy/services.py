import uuid
from datetime import timedelta

from django.conf import settings
from django.contrib.sessions.models import Session
from django.core.mail import send_mail
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from accounts.models import AuthIdentity, CustomUser, OneTimeToken

from .integration import domain
from .models import AccountDeletionRequest, AuditLog, Consent, DataSubjectRequest, Notification, ProcessingBasis
from .notification_types import MESSAGES


def policy():
    value = getattr(settings, "FOOTBY_PRIVACY_POLICY", None)
    if not value or not value.get("version") or not 1 <= value.get("request_days", 0) <= 365:
        raise ValidationError("Утверждённый регламент обработки и сроки не настроены")
    return value


def operator(user):
    if not user.is_active or not user.has_perm("privacy.change_datasubjectrequest"):
        raise PermissionDenied()


def audit(actor, action, resource):
    return AuditLog.objects.create(
        actor=actor, action=action, resource_type=resource._meta.model_name, resource_id=resource.pk
    )


def processing_allowed(subject_id, scope_id, purpose):
    now = timezone.now()
    bases = ProcessingBasis.objects.filter(
        subject_id=subject_id,
        scope_id=scope_id,
        purpose=purpose,
        revoked_at__isnull=True,
        valid_until__gt=now,
        review_at__gt=now,
    ).select_related("consent")
    for basis in bases:
        if basis.kind == "other":
            return True
        consent = basis.consent
        if (
            consent
            and consent.status == "active"
            and consent.review_at > now
            and consent.subject_id == subject_id
            and consent.scope_id == scope_id
            and consent.purpose == purpose
            and domain().authority_current(consent)
        ):
            return True
    return False


@transaction.atomic
def grant_basis(actor, data):
    operator(actor)
    p = policy()
    if data["purpose"] not in p.get("purposes", []) or data["document_version"] not in p.get("documents", []):
        raise ValidationError("Цель или документ не утверждены")
    if min(data["valid_until"], data["review_at"]) <= timezone.now():
        raise ValidationError("Срок основания истёк")
    consent = data.get("consent")
    if data["kind"] == "consent":
        if (
            not consent
            or (consent.subject_id, consent.scope_id, consent.purpose, consent.document_version)
            != (data["subject_id"], data["scope_id"], data["purpose"], data["document_version"])
            or consent.status != "active"
            or consent.review_at <= timezone.now()
            or not domain().authority_current(consent)
        ):
            raise ValidationError("Нет действующего согласия и полномочий")
    elif consent:
        raise ValidationError("Согласие не является иным основанием")
    basis = ProcessingBasis.objects.create(recorded_by=actor, **data)
    audit(actor, "basis.granted", basis)
    return basis


@transaction.atomic
def revoke_consent(actor, consent_id):
    consent = Consent.objects.select_for_update().get(pk=consent_id)
    if consent.representative_id != actor.pk:
        operator(actor)
    if consent.status != "revoked":
        consent.status, consent.revoked_at = "revoked", timezone.now()
        consent.save(update_fields=["status", "revoked_at"])
        ProcessingBasis.objects.filter(consent=consent, revoked_at__isnull=True).update(revoked_at=consent.revoked_at)
        audit(actor, "consent.revoked", consent)
        domain().processing_changed(
            consent.subject_id,
            consent.scope_id,
            consent.purpose,
            processing_allowed(consent.subject_id, consent.scope_id, consent.purpose),
        )
    return consent


@transaction.atomic
def revoke_basis(actor, basis_id):
    operator(actor)
    basis = ProcessingBasis.objects.select_for_update().get(pk=basis_id)
    if not basis.revoked_at:
        basis.revoked_at = timezone.now()
        basis.save(update_fields=["revoked_at"])
        audit(actor, "basis.revoked", basis)
        domain().processing_changed(
            basis.subject_id,
            basis.scope_id,
            basis.purpose,
            processing_allowed(basis.subject_id, basis.scope_id, basis.purpose),
        )
    return basis


@transaction.atomic
def create_subject_request(actor, subject_id, kind, details=""):
    if not domain().can_represent(actor, subject_id):
        raise PermissionDenied()
    p = policy()
    item = DataSubjectRequest.objects.create(
        requester=actor,
        subject_id=subject_id,
        kind=kind,
        details=details,
        policy_version=p["version"],
        due_at=timezone.now() + timedelta(days=p["request_days"]),
    )
    audit(actor, "subject_request.created", item)
    return item


@transaction.atomic
def resolve_request(actor, item_id, result):
    operator(actor)
    item = DataSubjectRequest.objects.select_for_update().get(pk=item_id)
    if item.status != "pending":
        raise ValidationError("Запрос уже обработан")
    item.status, item.result = "resolved", result
    item.resolved_by, item.resolved_at = actor, timezone.now()
    item.save()
    audit(actor, "subject_request.resolved", item)
    return item


@transaction.atomic
def delete_account(actor):
    actor = CustomUser.objects.select_for_update().get(pk=actor.pk)
    existing = AccountDeletionRequest.objects.filter(user=actor).first()
    if existing:
        return existing
    p = policy()
    item = AccountDeletionRequest.objects.create(
        user=actor, policy_version=p["version"], due_at=timezone.now() + timedelta(days=p["request_days"])
    )
    actor.is_active, actor.status = False, CustomUser.Status.DISABLED
    actor.set_unusable_password()
    actor.save()
    OneTimeToken.objects.filter(user=actor, used_at__isnull=True).update(used_at=timezone.now())
    for session in Session.objects.filter(expire_date__gt=timezone.now()).iterator():
        if session.get_decoded().get("_auth_user_id") == str(actor.pk):
            session.delete()
    item.domain_applied = domain().suspend_account(actor)
    item.save(update_fields=["domain_applied"])
    audit(actor, "account.deletion_requested", item)
    return item


@transaction.atomic
def finalize_deletion(actor, item_id, result):
    operator(actor)
    item = AccountDeletionRequest.objects.select_for_update().select_related("user").get(pk=item_id)
    if item.completed_at:
        raise ValidationError("Удаление уже завершено")
    if not item.domain_applied or not domain().finalize_account(item.user, item.policy_version):
        raise ValidationError("Проверка хранения и доменная процедура не завершены")
    user = item.user
    user.email, user.first_name, user.last_name = f"deleted-{uuid.uuid4()}@invalid.local", "", ""
    user.email_verified_at = None
    user.save()
    user.roles.all().delete()
    for profile_name in ("coachprofile", "parentprofile"):
        profile = getattr(user, profile_name, None)
        if profile:
            profile.delete()
    AuthIdentity.objects.filter(user=user).delete()
    OneTimeToken.objects.filter(user=user).delete()
    item.status, item.completed_at, item.completed_by, item.result = "completed", timezone.now(), actor, result
    item.save()
    audit(actor, "account.anonymized", item)
    return item


def visible_notification(item, user, role=None):
    adapter = domain()
    if role:
        checker = getattr(adapter, "can_view_in_role", None)
        return bool(user.is_active and checker and checker(user, item.resource_type, item.resource_id, role))
    return user.is_active and adapter.can_view(user, item.resource_type, item.resource_id)


@transaction.atomic
def notify(recipient, event_key, resource_type, resource_id, *, email=False, kind="access_changed"):
    # No caller-supplied payload: persistent content cannot contain child details.
    if kind not in MESSAGES:
        raise ValueError("Unsupported notification type")
    item, _created = Notification.objects.get_or_create(
        recipient=recipient,
        event_key=event_key,
        defaults={
            "type": kind,
            "resource_type": resource_type,
            "resource_id": resource_id,
            "safe_payload": {"message": MESSAGES[kind]},
            "email_requested": email,
        },
    )
    if email and not item.email_requested:
        item.email_requested = True
        item.save(update_fields=["email_requested"])
    if email and not item.email_delivered_at:
        transaction.on_commit(lambda: deliver(item.pk), robust=True)
    return item


@transaction.atomic
def deliver(item_id):
    item = Notification.objects.select_for_update(of=("self",)).select_related("recipient").get(pk=item_id)
    if not item.email_requested or item.email_delivered_at:
        return
    if not visible_notification(item, item.recipient):
        item.email_requested = False
        item.save(update_fields=["email_requested"])
        return
    send_mail(
        "FootBY",
        MESSAGES.get(item.type, MESSAGES["access_changed"])
        + ". Откройте кабинет FootBY: "
        + settings.FRONTEND_BASE_URL.rstrip("/")
        + "/",
        settings.DEFAULT_FROM_EMAIL,
        [item.recipient.email],
    )
    item.email_delivered_at = timezone.now()
    item.save(update_fields=["email_delivered_at"])


@transaction.atomic
def domain_event(actor, action, resource, recipients=(), *, event_key):
    """Call inside the domain mutation transaction for invitations, appointments,
    revocations, publications/corrections and archives. No notification on rollback.
    """
    if action not in {
        "invitation.created",
        "membership.assigned",
        "access.revoked",
        "assessment.published",
        "assessment.corrected",
        "team.archived",
        "team.deleted",
    }:
        raise ValueError("Unsupported audit event")
    audit(actor, action, resource)
    for recipient in recipients:
        notify(recipient, event_key, resource._meta.model_name, resource.pk, email=True)


@transaction.atomic
def grant_consent(actor, data):
    operator(actor)
    p = policy()
    if (
        data["purpose"] not in p.get("purposes", [])
        or data["document_version"] not in p.get("documents", [])
        or data["review_at"] <= timezone.now()
    ):
        raise ValidationError("Неутверждённое или просроченное согласие")
    consent = Consent(**data)
    if not domain().authority_current(consent):
        raise ValidationError("Полномочия представителя не подтверждены")
    consent.save()
    audit(actor, "consent.granted", consent)
    return consent


@transaction.atomic
def reconcile_deletion(actor, item_id):
    operator(actor)
    item = AccountDeletionRequest.objects.select_for_update().select_related("user").get(pk=item_id)
    if not item.completed_at and not item.domain_applied:
        item.domain_applied = domain().suspend_account(item.user)
        item.save(update_fields=["domain_applied"])
        audit(actor, "account.retention_review", item)
    return item
