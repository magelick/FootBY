import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from typing import ClassVar

import pytest
from django.contrib.sessions.models import Session
from django.db import close_old_connections, connection, transaction
from django.db.models.deletion import ProtectedError
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from rest_framework.test import APIClient

from accounts.models import CustomUser, OneTimeToken
from privacy import services
from privacy.integration import ClosedDomain
from privacy.models import AccountDeletionRequest, AuditLog, Consent, DataSubjectRequest, Notification, ProcessingBasis


class SyntheticDomain(ClosedDomain):
    """Only a contract test double; no substitute for missing BE02-05 integration."""

    allowed = True
    transitions: ClassVar[list] = []
    teams: ClassVar[dict] = {}
    represented: ClassVar[dict] = {}

    def can_represent(self, user, subject_id):
        return user.id == subject_id or (self.allowed and self.represented.get(subject_id) == user.pk)

    def authority_current(self, consent):
        return self.allowed and consent.authority_reference == "verified-synthetic"

    def can_view(self, user, resource_type, resource_id):
        return self.allowed

    def processing_changed(self, subject_id, scope_id, purpose, allowed):
        self.transitions.append((subject_id, scope_id, purpose, allowed))

    def suspend_account(self, user):
        for team in self.teams.values():
            if team["owner"] == user.pk:
                team["restricted"] = True
                team["review"] = True
        return True

    def finalize_account(self, user, policy_version):
        return True


@pytest.fixture
def setup(settings):
    settings.FOOTBY_PRIVACY_POLICY = {
        "version": "synthetic-v1",
        "request_days": 10,
        "purposes": ["profile", "photo"],
        "documents": ["synthetic-v1"],
    }
    settings.FOOTBY_PRIVACY_DOMAIN = "tests.test_privacy.SyntheticDomain"
    SyntheticDomain.allowed, SyntheticDomain.transitions, SyntheticDomain.teams = True, [], {}
    SyntheticDomain.represented = {}
    user = CustomUser.objects.create_user("parent@example.com", "LongPassphrase-739!", status="active")
    other = CustomUser.objects.create_user("other@example.com", "LongPassphrase-739!", status="active")
    admin = CustomUser.objects.create_superuser("operator@example.com", "LongPassphrase-739!", status="active")
    return user, other, admin


def client(user):
    c = APIClient()
    c.force_authenticate(user)
    return c


def consent_and_basis(admin, user, *, subject=None, scope=None, purpose="profile", kind="consent"):
    data = {
        "subject_id": subject or uuid.uuid4(),
        "scope_id": scope or uuid.uuid4(),
        "purpose": purpose,
        "document_version": "synthetic-v1",
        "review_at": timezone.now() + timedelta(days=10),
    }
    consent = services.grant_consent(
        admin, {**data, "representative": user, "authority_reference": "verified-synthetic"}
    )
    basis = services.grant_basis(
        admin,
        {
            **data,
            "kind": kind,
            "reference": "synthetic-approved",
            "valid_until": data["review_at"],
            "consent": consent if kind == "consent" else None,
        },
    )
    return consent, basis


@pytest.mark.django_db
def test_consent_basis_scope_and_authority(setup):
    user, other, admin = setup
    consent, basis = consent_and_basis(admin, user)
    second, second_basis = consent_and_basis(admin, other)
    assert services.processing_allowed(basis.subject_id, basis.scope_id, basis.purpose)
    assert client(other).post(f"/api/v1/consents/{consent.pk}/revoke").status_code == 404
    assert client(user).post(f"/api/v1/consents/{consent.pk}/revoke").status_code == 200
    assert not services.processing_allowed(basis.subject_id, basis.scope_id, basis.purpose)
    assert services.processing_allowed(second_basis.subject_id, second_basis.scope_id, second_basis.purpose)
    assert SyntheticDomain.transitions[-1] == (basis.subject_id, basis.scope_id, basis.purpose, False)
    second.refresh_from_db()
    assert second.status == "active"
    c, _b = consent_and_basis(admin, user, subject=basis.subject_id, scope=basis.scope_id)
    _, alternative = consent_and_basis(admin, user, subject=basis.subject_id, scope=basis.scope_id, kind="other")
    services.revoke_consent(user, c.pk)
    assert services.processing_allowed(basis.subject_id, basis.scope_id, basis.purpose)
    services.revoke_basis(admin, alternative.pk)
    assert not services.processing_allowed(basis.subject_id, basis.scope_id, basis.purpose)
    SyntheticDomain.allowed = False
    assert not services.processing_allowed(second_basis.subject_id, second_basis.scope_id, second_basis.purpose)
    SyntheticDomain.allowed = True
    Consent.objects.filter(pk=second.pk).update(review_at=timezone.now() - timedelta(seconds=1))
    assert not services.processing_allowed(second_basis.subject_id, second_basis.scope_id, second_basis.purpose)


@pytest.mark.django_db
def test_subject_requests_permissions_deadline_and_audit(setup):
    user, other, admin = setup
    c = client(user)
    assert c.post("/api/v1/data-subject-requests", {"subject_id": str(other.pk), "kind": "access"}).status_code == 403
    response = c.post("/api/v1/data-subject-requests", {"subject_id": str(user.pk), "kind": "access"})
    assert response.status_code == 201
    item = DataSubjectRequest.objects.get(pk=response.data["id"])
    assert timedelta(days=9) < item.due_at - timezone.now() <= timedelta(days=10)
    assert client(other).get(f"/api/v1/data-subject-requests/{item.pk}").status_code == 404
    assert client(other).get("/api/v1/data-subject-requests").data["count"] == 0
    assert c.post(f"/api/v1/data-subject-requests/{item.pk}/resolve", {"result": "done"}).status_code == 403
    assert c.get("/api/v1/audit-logs").status_code == 403
    assert (
        client(admin)
        .post(f"/api/v1/data-subject-requests/{item.pk}/resolve", {"result": "synthetic completed"})
        .status_code
        == 200
    )
    assert (
        client(admin).post(f"/api/v1/data-subject-requests/{item.pk}/resolve", {"result": "again"}).status_code == 400
    )
    assert list(AuditLog.objects.values_list("action", flat=True)) == [
        "subject_request.created",
        "subject_request.resolved",
    ]
    assert "result" not in client(admin).get("/api/v1/audit-logs").data["results"][0]
    assert (
        c.post(
            "/api/v1/data-subject-requests", {"subject_id": str(user.pk), "kind": "erase", "status": "resolved"}
        ).status_code
        == 400
    )


@pytest.mark.django_db
def test_deletion_sessions_retention_and_finalization(setup):
    user, other, admin = setup
    session_client = APIClient()
    session_client.force_login(user)
    token = OneTimeToken.issue(user, "reset")
    _consent, basis = consent_and_basis(admin, user)
    SyntheticDomain.teams = {"synthetic": {"owner": user.pk, "cards": ["preserved"], "restricted": False}}
    assert session_client.get("/api/v1/me/deletion-request").status_code == 200
    assert session_client.post("/api/v1/me/deletion-request", {"confirmed": False}).status_code == 400
    response = session_client.post("/api/v1/me/deletion-request", {"confirmed": True})
    assert response.status_code == 202
    item = AccountDeletionRequest.objects.get(user=user)
    assert item.domain_applied
    assert not Session.objects.exists()
    assert OneTimeToken.objects.get(digest=OneTimeToken.hash(token)).used_at
    assert session_client.get("/api/v1/me").status_code in (401, 403)
    assert SyntheticDomain.teams["synthetic"]["cards"] == ["preserved"]
    assert SyntheticDomain.teams["synthetic"]["restricted"] and SyntheticDomain.teams["synthetic"]["review"]
    assert ProcessingBasis.objects.filter(pk=basis.pk).exists()
    assert services.delete_account(user).pk == item.pk
    with pytest.raises(ProtectedError):
        user.delete()
    services.finalize_deletion(admin, item.pk, "retention reviewed synthetic")
    user.refresh_from_db()
    assert not user.is_active and not user.first_name and user.email.endswith("@invalid.local")
    assert not user.has_usable_password()
    assert AuditLog.objects.filter(action="account.anonymized").exists()
    other.refresh_from_db()
    assert other.is_active


@pytest.mark.django_db
def test_closed_dependencies_and_policy(setup, settings):
    user, _, admin = setup
    settings.FOOTBY_PRIVACY_DOMAIN = "privacy.integration.ClosedDomain"
    assert not services.processing_allowed(uuid.uuid4(), uuid.uuid4(), "photo")
    with pytest.raises(ValidationError):
        consent_and_basis(admin, user)
    assert client(user).get("/api/v1/me/deletion-request").data["impact"]["ready"] is False
    item = services.delete_account(user)
    assert not item.domain_applied
    with pytest.raises(ValidationError):
        services.finalize_deletion(admin, item.pk, "unverified")
    settings.FOOTBY_PRIVACY_DOMAIN = "tests.test_privacy.SyntheticDomain"
    assert services.reconcile_deletion(admin, item.pk).domain_applied
    settings.FOOTBY_PRIVACY_POLICY = None
    with pytest.raises(ValidationError):
        services.create_subject_request(admin, admin.pk, "erase")


@pytest.mark.django_db
def test_notifications_dedup_rollback_revocation(setup, django_capture_on_commit_callbacks, mailoutbox):
    user, other, admin = setup
    resource = services.create_subject_request(user, user.pk, "access")
    event = uuid.uuid4()
    with django_capture_on_commit_callbacks(execute=True):
        first = services.notify(user, event, "player", uuid.uuid4(), email=True)
        assert services.notify(user, event, "player", first.resource_id, email=True).pk == first.pk
    assert len(mailoutbox) == 1 and Notification.objects.count() == 1
    assert "parent@example" not in str(first.safe_payload)
    services.deliver(first.pk)
    assert len(mailoutbox) == 1
    assert client(user).get("/api/v1/notifications").data["count"] == 1
    assert client(other).post(f"/api/v1/notifications/{first.pk}/read").status_code == 404
    assert client(user).post(f"/api/v1/notifications/{first.pk}/read").status_code == 200
    SyntheticDomain.allowed = False
    assert client(user).get("/api/v1/notifications").data["count"] == 0
    assert client(user).post(f"/api/v1/notifications/{first.pk}/read").status_code == 404
    with django_capture_on_commit_callbacks(execute=True):
        services.notify(user, uuid.uuid4(), "player", uuid.uuid4(), email=True)
    assert len(mailoutbox) == 1
    count = Notification.objects.count()
    with django_capture_on_commit_callbacks(execute=True), pytest.raises(RuntimeError), transaction.atomic():
        services.domain_event(admin, "assessment.published", resource, [user], event_key=uuid.uuid4())
        raise RuntimeError("rollback")
    assert Notification.objects.count() == count
    assert not AuditLog.objects.filter(action="assessment.published").exists()
    with django_capture_on_commit_callbacks(execute=True):
        services.domain_event(admin, "assessment.corrected", resource, [user], event_key=uuid.uuid4())
    assert AuditLog.objects.filter(action="assessment.corrected").exists()


@pytest.mark.django_db(transaction=True)
def test_parallel_notification_unique(setup):
    if connection.vendor != "postgresql":
        pytest.skip("Real row/unique contention tested by KROK PostgreSQL scenario")
    user, _, _ = setup
    key, resource_id = uuid.uuid4(), uuid.uuid4()

    def send(_):
        close_old_connections()
        try:
            return services.notify(CustomUser.objects.get(pk=user.pk), key, "player", resource_id).pk
        finally:
            close_old_connections()

    with ThreadPoolExecutor(max_workers=2) as pool:
        ids = list(pool.map(send, range(2)))
    assert ids[0] == ids[1] and Notification.objects.count() == 1


@pytest.mark.django_db
def test_notification_email_retry_and_no_unrequested_delivery(
    setup, django_capture_on_commit_callbacks, mailoutbox, monkeypatch
):
    user, _, _ = setup
    silent = services.notify(user, uuid.uuid4(), "player", uuid.uuid4())
    services.deliver(silent.pk)
    assert len(mailoutbox) == 0
    original = services.send_mail

    def broken(*args, **kwargs):
        raise OSError("synthetic SMTP failure")

    monkeypatch.setattr(services, "send_mail", broken)
    with django_capture_on_commit_callbacks(execute=True):
        item = services.notify(user, uuid.uuid4(), "player", uuid.uuid4(), email=True)
    item.refresh_from_db()
    assert item.email_delivered_at is None
    monkeypatch.setattr(services, "send_mail", original)
    services.deliver(item.pk)
    item.refresh_from_db()
    assert item.email_delivered_at and len(mailoutbox) == 1


@pytest.mark.django_db
def test_authority_transition_subject_results_and_csrf(setup):
    user, _, admin = setup
    child = uuid.uuid4()
    SyntheticDomain.represented[child] = user.pk
    item = services.create_subject_request(user, child, "access")
    services.resolve_request(admin, item.pk, "synthetic private result")
    assert client(user).get(f"/api/v1/data-subject-requests/{item.pk}").status_code == 200
    SyntheticDomain.allowed = False
    assert client(user).get(f"/api/v1/data-subject-requests/{item.pk}").status_code == 404
    assert client(user).get("/api/v1/data-subject-requests").data["count"] == 0
    c = APIClient(enforce_csrf_checks=True)
    c.force_login(user)
    assert c.post("/api/v1/me/deletion-request", {"confirmed": True}).status_code == 403
    assert c.get("/api/v1/me").status_code == 200
    paths = client(admin).get("/api/v1/schema/").data["paths"]
    for path in ("/api/v1/consents", "/api/v1/notifications", "/api/v1/data-subject-requests"):
        assert path in paths


@pytest.mark.django_db(transaction=True)
def test_parallel_deletion_idempotent(setup):
    if connection.vendor != "postgresql":
        pytest.skip("Real row locks tested by KROK PostgreSQL scenario")
    user, _, _ = setup

    def delete(_):
        close_old_connections()
        try:
            return services.delete_account(CustomUser.objects.get(pk=user.pk)).pk
        finally:
            close_old_connections()

    with ThreadPoolExecutor(max_workers=2) as pool:
        ids = list(pool.map(delete, range(2)))
    assert ids[0] == ids[1] and AccountDeletionRequest.objects.count() == 1
    assert AuditLog.objects.filter(action="account.deletion_requested").count() == 1
