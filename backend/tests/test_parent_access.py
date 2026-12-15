import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest
from django.db import close_old_connections, connection
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, Throttled
from rest_framework.test import APIClient

from accounts.models import CustomUser, UserRole
from accounts.views import Conflict
from parent_access import services
from parent_access.models import (
    AccessAudit,
    AccessEvidence,
    AccessNotification,
    CoachDirectory,
    ParentPlayer,
    PlayerAccessRequest,
    PlayerInvitation,
)


# Synthetic policy at the absent BE02/03 boundary. This does not claim integration
# with their player/media endpoints. All BE05 persistence and concurrency are real.
def synthetic_policy(user, team_id, player_id, *, action, basis):
    if str(team_id) != "00000000-0000-0000-0000-000000000001" or (action != "request" and basis != "synthetic-basis"):
        raise PermissionDenied()
    if action == "manage" and user.email != "coach@example.com":
        raise PermissionDenied()


@pytest.fixture
def world(settings):
    settings.FOOTBY_PARENT_ACCESS_POLICY = "tests.test_parent_access.synthetic_policy"

    def user(email, role):
        u = CustomUser.objects.create_user(email, status="active", email_verified_at=timezone.now())
        UserRole.objects.create(user=u, role=role)
        return u

    coach = user("coach@example.com", "coach")
    parent = user("parent@example.com", "parent")
    operator = CustomUser.objects.create_user("operator@example.com", is_staff=True)
    CoachDirectory.objects.create(coach=coach, approved_by=operator, listed=True)
    e = AccessEvidence.objects.create(
        parent=parent,
        team_id=uuid.UUID(int=1),
        player_id=uuid.uuid4(),
        verification="operator-reference",
        basis="synthetic-basis",
        scope=["profile", "media", "assessments"],
        verified_by=operator,
        expires_at=timezone.now() + timedelta(days=30),
    )
    return coach, parent, e


@pytest.mark.django_db
def test_approval_is_atomic_idempotent_and_status_is_not_permission(world):
    coach, parent, e = world
    r = services.create_request(parent, coach)
    with pytest.raises(PermissionDenied):
        services.require_access(parent, e.team_id, e.player_id)
    services.resolve_request(coach, r.pk, "approve", e.pk)
    with pytest.raises(Conflict):
        services.resolve_request(coach, r.pk, "approve", e.pk)
    assert ParentPlayer.objects.count() == AccessNotification.objects.count() == 1
    assert services.require_access(parent, e.team_id, e.player_id).basis == e.basis
    r = services.create_request(parent, coach)
    services.resolve_request(coach, r.pk, "approve", e.pk)
    assert ParentPlayer.objects.count() == AccessNotification.objects.count() == 1


@pytest.mark.django_db
def test_expiry_rejection_cancel_and_limits(world, settings):
    coach, parent, e = world
    r = services.create_request(parent, coach)
    with pytest.raises(Conflict):
        services.create_request(parent, coach)
    PlayerAccessRequest.objects.filter(pk=r.pk).update(expires_at=timezone.now() - timedelta(seconds=1))
    assert services.resolve_request(coach, r.pk, "approve", e.pk).status == "expired"
    r = services.create_request(parent, coach)
    services.resolve_request(coach, r.pk, "reject")
    with pytest.raises(Throttled):
        services.create_request(parent, coach)
    settings.FOOTBY_ACCESS_RETRY_HOURS = 0
    r = services.create_request(parent, coach)
    assert services.resolve_request(parent, r.pk, "cancel").status == "cancelled"
    settings.FOOTBY_ACCESS_REQUESTS_PER_HOUR = 1
    with pytest.raises(Throttled):
        services.create_request(parent, coach)
    assert not ParentPlayer.objects.exists()


@pytest.mark.django_db
def test_tokens_recipient_expiry_single_use_and_verification(world):
    coach, parent, e = world
    i, raw = services.invite(coach, e.pk)
    assert raw not in i.digest and str(e.player_id) not in raw
    stranger = CustomUser.objects.create_user("stranger@example.com", status="active", email_verified_at=timezone.now())
    UserRole.objects.create(user=stranger, role="parent")
    from rest_framework.exceptions import ValidationError

    with pytest.raises(ValidationError):
        services.accept(stranger, raw)
    e.revoked_at = timezone.now()
    e.save()
    with pytest.raises(PermissionDenied):
        services.accept(parent, raw)
    assert not ParentPlayer.objects.exists()
    AccessEvidence.objects.filter(pk=e.pk).update(revoked_at=None)
    e.refresh_from_db()
    PlayerInvitation.objects.filter(pk=i.pk).update(expires_at=timezone.now() - timedelta(seconds=1))
    assert services.accept(parent, raw) is None
    i.refresh_from_db()
    assert i.status == "expired"
    i, raw = services.invite(coach, e.pk)
    services.accept(parent, raw)
    with pytest.raises(Conflict):
        services.accept(parent, raw)
    assert ParentPlayer.objects.count() == 1


@pytest.mark.django_db
def test_evidence_and_live_issuer_authority(world):
    coach, parent, e = world
    _i, raw = services.invite(coach, e.pk)
    coach.email = "removed@example.com"
    coach.save()
    with pytest.raises(PermissionDenied):
        services.accept(parent, raw)
    coach.email = "coach@example.com"
    coach.save()
    AccessEvidence.objects.filter(pk=e.pk).update(verification="")
    e.refresh_from_db()
    with pytest.raises(PermissionDenied):
        services.accept(parent, raw)
    AccessEvidence.objects.filter(pk=e.pk).update(verification="verified", scope=[])
    e.refresh_from_db()
    with pytest.raises(PermissionDenied):
        services.accept(parent, raw)


@pytest.mark.django_db
def test_revoke_get_list_media_notifications_and_isolation(world):
    coach, parent, e = world
    _, raw = services.invite(coach, e.pk)
    first = services.accept(parent, raw)
    e.pk = uuid.uuid4()
    e.player_id = uuid.uuid4()
    e.save(force_insert=True)
    _, raw = services.invite(coach, e.pk)
    second = services.accept(parent, raw)
    other = CustomUser.objects.create_user("other@example.com", status="active", email_verified_at=timezone.now())
    UserRole.objects.create(user=other, role="parent")
    e.pk, e.parent, e.player_id = uuid.uuid4(), other, first.player_id
    e.save(force_insert=True)
    _, raw = services.invite(coach, e.pk)
    third = services.accept(other, raw)
    client = APIClient()
    client.force_authenticate(parent)
    assert client.get("/api/v1/me/children").data["count"] == 2
    assert client.get(f"/api/v1/me/children/{first.pk}").status_code == 200
    services.require_access(parent, first.team_id, first.player_id, "media")
    services.notify(first.pk, "safe-event")
    assert services.notify(first.pk, "safe-event").event_key == "safe-event"
    services.revoke(coach, first.pk, "representative authority ended")
    assert client.get("/api/v1/me/children").data["count"] == 1
    assert client.get(f"/api/v1/me/children/{first.pk}").status_code == 404
    for scope in ["profile", "media", "assessments"]:
        with pytest.raises(PermissionDenied):
            services.require_access(parent, first.team_id, first.player_id, scope)
    with pytest.raises(PermissionDenied):
        services.notify(first.pk, "new-event")
    assert client.get("/api/v1/access-notifications").data["count"] == 1
    services.require_access(parent, second.team_id, second.player_id)
    services.require_access(other, third.team_id, third.player_id)
    assert AccessAudit.objects.get(action="revoke").reason == "representative authority ended"


@pytest.mark.django_db
def test_api_permissions_allowlist_search_and_deny_default(world, settings):
    coach, parent, e = world
    client = APIClient()
    assert client.get("/api/v1/coach-search").status_code == 403
    client.force_authenticate(parent)
    assert client.get("/api/v1/coach-search").data["results"] == [
        {"id": str(coach.pk), "first_name": "", "last_name": ""}
    ]
    assert (
        client.post(
            "/api/v1/access-requests", {"target_coach": str(coach.pk), "status": "approved"}, format="json"
        ).status_code
        == 400
    )
    result = client.post("/api/v1/access-requests", {"target_coach": str(coach.pk)}, format="json")
    assert result.status_code == 201
    pk = result.data["id"]
    assert (
        client.post(f"/api/v1/access-requests/{pk}/approve", {"evidence_id": str(e.pk)}, format="json").status_code
        == 403
    )
    client.force_authenticate(coach)
    assert (
        client.post(f"/api/v1/access-requests/{pk}/approve", {"evidence_id": str(e.pk)}, format="json").status_code
        == 200
    )
    settings.FOOTBY_PARENT_ACCESS_POLICY = "parent_access.policy.deny"
    client.force_authenticate(parent)
    assert client.get("/api/v1/me/children").data["count"] == 0
    with pytest.raises(PermissionDenied):
        services.require_access(parent, e.team_id, e.player_id, "media")


@pytest.mark.django_db(transaction=True)
def test_parallel_approval(world):
    if connection.vendor != "postgresql":
        pytest.skip("Row-lock concurrency is verified by the PostgreSQL integration scenario")
    coach, parent, e = world
    r = services.create_request(parent, coach)

    def approve(_):
        close_old_connections()
        try:
            services.resolve_request(coach, r.pk, "approve", e.pk)
            return "approved"
        except Conflict:
            return "conflict"
        finally:
            close_old_connections()

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(approve, range(2))) == ["approved", "conflict"]
    assert ParentPlayer.objects.count() == AccessNotification.objects.count() == 1


@pytest.mark.django_db
def test_old_invitation_cannot_restore_revoked_grant(world):
    coach, parent, e = world
    _, raw = services.invite(coach, e.pk)
    grant = services.accept(parent, raw)
    old, pending = services.invite(coach, e.pk)
    services.revoke(parent, grant.pk, "Access no longer wanted")
    old.refresh_from_db()
    assert old.status == "cancelled"
    with pytest.raises(Conflict):
        services.accept(parent, pending)
    assert not ParentPlayer.objects.filter(revoked_at__isnull=True).exists()
    assert AccessNotification.objects.count() == 1
    # A fresh explicit coach decision can grant access again.
    _, fresh = services.invite(coach, e.pk)
    new = services.accept(parent, fresh)
    assert new.pk != grant.pk
    with pytest.raises(PermissionDenied):
        services.notify(grant.pk, "stale-event")


@pytest.mark.django_db
def test_evidence_immutable_binding_and_corruption_fails_closed(world):
    from django.core.exceptions import ValidationError

    coach, parent, e = world
    _, raw = services.invite(coach, e.pk)
    e.player_id = uuid.uuid4()
    with pytest.raises(ValidationError):
        e.save()
    e.refresh_from_db()
    g = services.accept(parent, raw)
    # Simulate corruption outside the supported operator path.
    AccessEvidence.objects.filter(pk=e.pk).update(player_id=uuid.uuid4())
    with pytest.raises(PermissionDenied):
        services.require_access(parent, g.team_id, g.player_id)
    assert ParentPlayer.objects.get(pk=g.pk).revoked_at is None


@pytest.mark.django_db
def test_non_object_json_is_validation_error(world):
    _, parent, _ = world
    c = APIClient()
    c.force_authenticate(parent)
    for value in [123, [{"status": "approved"}], [], "text", None]:
        response = c.generic(
            "POST", "/api/v1/access-requests", __import__("json").dumps(value), content_type="application/json"
        )
        assert response.status_code == 400
