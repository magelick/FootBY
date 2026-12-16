import io
from datetime import timedelta
from urllib.parse import parse_qs, urlsplit

import pytest
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.utils import timezone
from PIL import Image
from rest_framework.test import APIClient

from accounts.models import CoachProfile, CustomUser, OneTimeToken, UserRole
from privacy.models import AccountDeletionRequest
from teams.models import Player, Team, TeamCoach, TeamEvent, TeamPlayer


@pytest.fixture(autouse=True)
def reset_limits():
    cache.clear()


def active(email="coach-fe02@example.test", coach=True):
    user = CustomUser.objects.create_user(
        email, "  Synthetic-739-Password!  ", first_name="Same", last_name="Name", status="active"
    )
    if coach:
        UserRole.objects.create(user=user, role="coach")
        CoachProfile.objects.create(user=user)
    return user


def token(mail):
    link = next(line for line in mail.body.splitlines() if line.startswith("http"))
    assert "token=" not in urlsplit(link).query
    return parse_qs(urlsplit(link).fragment)["token"][0]


@pytest.mark.django_db
def test_fe02_verification_resend_throttle_and_role_context(mailoutbox):
    client = APIClient()
    data = {
        "email": "new-fe02@example.test",
        "first_name": "Same",
        "last_name": "Name",
        "password": "  Synthetic-739-Password!  ",
    }
    assert client.post("/api/v1/auth/register", data, format="json").status_code == 201
    user = CustomUser.objects.get(email=data["email"])
    assert client.post("/api/v1/auth/login", {"email": user.email, "password": data["password"]}).status_code == 400
    a = client.post("/api/v1/auth/resend-verification", {"email": user.email})
    b = client.post("/api/v1/auth/resend-verification", {"email": "unknown-fe02@example.test"})
    assert a.status_code == b.status_code == 202 and a.data == b.data
    assert len(mailoutbox) == 1
    OneTimeToken.objects.filter(user=user).update(created_at=timezone.now() - timedelta(seconds=61))
    assert client.post("/api/v1/auth/resend-verification", {"email": user.email}).status_code == 202
    assert len(mailoutbox) == 2
    assert client.post("/api/v1/auth/resend-verification", {"email": user.email}).status_code == 429
    cache.clear()
    raw = token(mailoutbox[-1])
    assert client.post("/api/v1/auth/verify-email", {"token": raw}).status_code == 200
    assert client.post("/api/v1/auth/verify-email", {"token": raw}).status_code == 400
    assert client.post("/api/v1/auth/login", {"email": user.email, "password": data["password"]}).status_code == 200
    assert client.post("/api/v1/me/roles", {"role": "coach"}).status_code == 201
    assert client.post("/api/v1/me/roles", {"role": "parent"}).status_code == 201
    assert client.post("/api/v1/me/roles", {"role": "parent"}).status_code == 409
    assert client.post("/api/v1/me/role-context", {"role": "parent"}).status_code == 200
    assert client.get("/api/v1/me/role-context").data == {"role": "parent"}
    assert client.get("/api/v1/me").data["role_context"] == "parent"
    assert CustomUser.objects.filter(email=user.email).count() == 1


@pytest.mark.django_db
def test_fe02_reset_link_expiry_single_use_and_exact_password(mailoutbox):
    user = active()
    prior = APIClient()
    assert prior.login(email=user.email, password="  Synthetic-739-Password!  ")
    client = APIClient()
    assert client.post("/api/v1/auth/password-reset", {"email": user.email}).status_code == 202
    raw = token(mailoutbox[-1])
    expired = OneTimeToken.issue(user, "reset", lifetime=timedelta(seconds=-1))
    new = "  New-Synthetic-745-Password!  "
    assert client.post("/api/v1/auth/password-reset/confirm", {"token": expired, "password": new}).status_code == 400
    assert client.post("/api/v1/auth/password-reset/confirm", {"token": raw, "password": new}).status_code == 204
    assert client.post("/api/v1/auth/password-reset/confirm", {"token": raw, "password": new}).status_code == 400
    cache.clear()
    assert (
        client.post("/api/v1/auth/login", {"email": user.email, "password": "  Synthetic-739-Password!  "}).status_code
        == 400
    )
    assert client.post("/api/v1/auth/login", {"email": user.email, "password": new}).status_code == 200
    assert prior.get("/api/v1/me").status_code == 403


@pytest.mark.django_db(transaction=True)
def test_fe02_own_profile_private_photo_validation_and_isolation(settings, tmp_path):
    settings.PRIVATE_MEDIA_ROOT = tmp_path
    user = active()
    outsider = active("other-fe02@example.test", coach=False)
    client = APIClient()
    assert client.login(email=user.email, password="  Synthetic-739-Password!  ")
    assert (
        client.patch(
            "/api/v1/me/profile",
            {"first_name": "Changed", "contact": "Own contact", "education": "Own education"},
            format="json",
        ).status_code
        == 200
    )
    user.refresh_from_db()
    assert user.first_name == "Changed"
    assert CoachProfile.objects.get(user=user).education == "Own education"
    assert (
        client.post(
            "/api/v1/me/photo", {"photo": SimpleUploadedFile("invalid.png", b"not-image", content_type="image/png")}
        ).status_code
        == 400
    )
    buf = io.BytesIO()
    Image.new("RGB", (40, 40), "blue").save(buf, format="PNG")
    assert (
        client.post(
            "/api/v1/me/photo", {"photo": SimpleUploadedFile("profile.png", buf.getvalue(), content_type="image/png")}
        ).status_code
        == 200
    )
    response = client.get("/api/v1/me/photo")
    assert response.status_code == 200 and response["Cache-Control"] == "no-store, private"
    assert b"".join(response.streaming_content).startswith(b"\x89PNG")
    assert client.get("/api/v1/me/profile").data["has_photo"] is True
    other = APIClient()
    other.force_authenticate(outsider)
    assert other.get("/api/v1/me/photo").status_code == 403
    assert other.get("/api/v1/me/profile").data["email"] == outsider.email
    assert other.get(f"/api/v1/users/{user.pk}").status_code == 404
    assert client.delete("/api/v1/me/photo").status_code == 204
    assert not list((tmp_path / "coach_profiles").glob("*.png"))
    assert client.get("/api/v1/me/photo").status_code == 404


@pytest.mark.django_db(transaction=True)
def test_fe02_real_account_deletion_adapter_retains_children_and_team_history():
    user = active()
    assistant = active("assistant-fe02@example.test")
    team = Team.objects.create(name="Synthetic retained team")
    TeamCoach.objects.create(team=team, coach=user, role="primary")
    TeamCoach.objects.create(team=team, coach=assistant, role="assistant")
    player = Player.objects.create(first_name="Synthetic", last_name="Child")
    TeamPlayer.objects.create(team=team, player=player, added_by=user, join_reason="Synthetic retention fixture")
    client = APIClient()
    assert client.login(email=user.email, password="  Synthetic-739-Password!  ")
    with override_settings(FOOTBY_PRIVACY_DOMAIN="accounts.privacy_domain.AccountDomain", FOOTBY_PRIVACY_POLICY=None):
        impact = client.get("/api/v1/me/deletion-request").data["impact"]
        assert impact["ready"] is False and impact["teams"][0]["id"] == str(team.pk)
    policy = {"version": "synthetic-fe02-test-only", "request_days": 7}
    with override_settings(FOOTBY_PRIVACY_DOMAIN="accounts.privacy_domain.AccountDomain", FOOTBY_PRIVACY_POLICY=policy):
        impact = client.get("/api/v1/me/deletion-request").data["impact"]
        assert impact["ready"] is True and impact["teams"][0]["consequence"] == "restricted_pending_retention_review"
        assert client.post("/api/v1/me/deletion-request", {"confirmed": False}, format="json").status_code == 400
        result = client.post("/api/v1/me/deletion-request", {"confirmed": True}, format="json")
        assert result.status_code == 202 and result.data["domain_applied"] is True
    user.refresh_from_db()
    team.refresh_from_db()
    assert not user.is_active and not user.has_usable_password()
    assert client.get("/api/v1/me").status_code == 403
    assert team.status == "restricted" and team.retention_review_required_at
    assert TeamCoach.objects.get(team=team, coach=user).status == "ended"
    assert TeamCoach.objects.get(team=team, coach=assistant).status == "active"
    assert TeamEvent.objects.filter(team=team, action="coach_left").exists()
    assert Player.objects.filter(pk=player.pk).exists() and TeamPlayer.objects.filter(player=player, team=team).exists()
    request = AccountDeletionRequest.objects.get(user=user)
    assert request.domain_applied and timezone.now() < request.due_at <= timezone.now() + timedelta(days=7)


@pytest.mark.django_db(transaction=True)
def test_fe02_postgres_concurrent_leave_and_account_deletion_returns_retry_without_deadlock():
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    from django.db import close_old_connections, connection, transaction

    from teams.services import leave_team

    if connection.vendor != "postgresql":
        pytest.skip("Real PostgreSQL row and deferred FK locks are required")
    user = active("concurrent-fe02@example.test")
    team = Team.objects.create(name="Concurrent synthetic team")
    TeamCoach.objects.create(team=team, coach=user, role="primary")
    player = Player.objects.create(first_name="Synthetic", last_name="Retained")
    TeamPlayer.objects.create(team=team, player=player, added_by=user, join_reason="Synthetic retention fixture")
    team_locked, actor_locked = Event(), Event()

    def concurrent_leave():
        close_old_connections()
        try:
            with transaction.atomic():
                locked = Team.objects.select_for_update().get(pk=team.pk)
                TeamCoach.objects.select_for_update().get(team=locked, coach=user, status="active")
                team_locked.set()
                assert actor_locked.wait(10)
                leave_team(team.pk, CustomUser.objects.get(pk=user.pk), "Synthetic concurrent leave")
                # Commit checks the real TeamEvent actor FK while the deletion
                # transaction owns that account row. No mock lock is used.
        finally:
            close_old_connections()

    policy = {"version": "synthetic-fe02-concurrency-only", "request_days": 7}
    client = APIClient()
    assert client.login(email=user.email, password="  Synthetic-739-Password!  ")
    with override_settings(FOOTBY_PRIVACY_DOMAIN="accounts.privacy_domain.AccountDomain", FOOTBY_PRIVACY_POLICY=policy):
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(concurrent_leave)
            assert team_locked.wait(10)
            with transaction.atomic():
                CustomUser.objects.select_for_update().get(pk=user.pk)
                actor_locked.set()
                result = client.post("/api/v1/me/deletion-request", {"confirmed": True}, format="json")
                assert result.status_code == 409
            future.result(timeout=10)
        user.refresh_from_db()
        assert user.is_active and user.check_password("  Synthetic-739-Password!  ")
        assert not AccountDeletionRequest.objects.filter(user=user).exists()
        assert client.get("/api/v1/me").status_code == 200
        assert client.post("/api/v1/me/deletion-request", {"confirmed": True}, format="json").status_code == 202
    assert AccountDeletionRequest.objects.get(user=user).domain_applied
    assert Player.objects.filter(pk=player.pk).exists()
    assert TeamEvent.objects.filter(team=team, action="coach_left").count() == 1
