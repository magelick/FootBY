import os
import subprocess
import sys
import uuid
from datetime import timedelta

import pytest
from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import AuthIdentity, CustomUser, OneTimeToken, UserRole


@pytest.fixture(autouse=True)
def clear_throttle():
    cache.clear()


@pytest.mark.django_db
@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
def test_registration_unique_email_password_hash_and_migration_schema(mailoutbox):
    client = APIClient()
    first = {
        "email": "  TEST@Example.com ",
        "password": "LongPassphrase-739!",
        "first_name": "Илья",
        "last_name": "Петров",
    }
    response = client.post("/api/v1/auth/register", first, format="json")
    assert response.status_code == 201
    user = CustomUser.objects.get(pk=response.data["id"])
    assert user.email == "test@example.com"
    assert user.password.startswith("argon2$")
    assert not user.check_password("wrong")
    assert user.status == "pending"
    assert len(mailoutbox) == 1
    second = {**first, "email": "other@example.com"}
    assert client.post("/api/v1/auth/register", second, format="json").status_code == 201
    conflict = client.post("/api/v1/auth/register", {**first, "email": "TEST@example.com"}, format="json")
    assert conflict.status_code == 409
    assert conflict.data["code"] == "conflict"
    assert CustomUser.objects.count() == 2
    assert isinstance(user.id, uuid.UUID)


@pytest.mark.django_db
def test_csrf_and_session_deletion():
    user = CustomUser.objects.create_user(
        "a@example.com", "LongPassphrase-739!", first_name="A", last_name="B", status="active"
    )
    client = APIClient(enforce_csrf_checks=True)
    csrf = client.get("/api/v1/auth/csrf").data["csrfToken"]
    login = client.post(
        "/api/v1/auth/login",
        {"email": user.email, "password": "LongPassphrase-739!"},
        format="json",
        HTTP_X_CSRFTOKEN=csrf,
    )
    assert login.status_code == 200
    assert client.post("/api/v1/me/roles", {"role": "coach"}, format="json").status_code == 403
    csrf = client.get("/api/v1/auth/csrf").data["csrfToken"]
    assert client.post("/api/v1/me/roles", {"role": "coach"}, format="json", HTTP_X_CSRFTOKEN=csrf).status_code == 201
    assert client.get("/api/v1/me").status_code == 200
    user.delete()
    assert client.get("/api/v1/me").status_code in (401, 403)


@pytest.mark.django_db
def test_tokens_expire_and_single_use():
    user = CustomUser.objects.create_user("a@example.com", "LongPassphrase-739!", first_name="A", last_name="B")
    client = APIClient()
    expired = OneTimeToken.issue(user, OneTimeToken.Purpose.VERIFY, lifetime=timedelta(seconds=-1))
    assert client.post("/api/v1/auth/verify-email", {"token": expired}).status_code == 400
    raw = OneTimeToken.issue(user, OneTimeToken.Purpose.VERIFY)
    assert client.post("/api/v1/auth/verify-email", {"token": raw}).status_code == 200
    assert client.post("/api/v1/auth/verify-email", {"token": raw}).status_code == 400
    reset = OneTimeToken.issue(user, OneTimeToken.Purpose.RESET)
    assert (
        client.post(
            "/api/v1/auth/password-reset/confirm", {"token": reset, "password": "NewPassphrase-741!"}
        ).status_code
        == 204
    )
    assert (
        client.post(
            "/api/v1/auth/password-reset/confirm", {"token": reset, "password": "AnotherPassphrase-742!"}
        ).status_code
        == 400
    )
    assert user.refresh_from_db() is None
    assert user.check_password("NewPassphrase-741!")
    assert OneTimeToken.objects.get(digest=OneTimeToken.hash(reset)).used_at <= timezone.now()


@pytest.mark.django_db
def test_permissions_validation_conflict_and_roles():
    user = CustomUser.objects.create_user(
        "a@example.com", "LongPassphrase-739!", first_name="A", last_name="B", status="active"
    )
    other = CustomUser.objects.create_user(
        "b@example.com", "LongPassphrase-739!", first_name="A", last_name="B", status="active"
    )
    client = APIClient()
    assert client.get("/api/v1/me").status_code in (401, 403)
    client.force_authenticate(user=user)
    assert client.get(f"/api/v1/users/{other.id}").status_code == 404
    assert client.post("/api/v1/me/roles", {"role": "admin"}, format="json").status_code == 400
    assert client.post("/api/v1/me/role-context", {"role": "coach"}, format="json").status_code == 403
    assert client.post("/api/v1/me/roles", {"role": "coach", "user": str(other.id)}, format="json").status_code == 400
    assert client.post("/api/v1/me/roles", {"role": "coach"}, format="json").status_code == 201
    assert UserRole.objects.filter(user=user, role="coach").exists()
    assert not UserRole.objects.filter(user=other).exists()
    assert client.post("/api/v1/me/roles", {"role": "coach"}, format="json").status_code == 409


@pytest.mark.django_db
def test_throttle_and_non_enumerating_reset():
    client = APIClient()
    for _ in range(5):
        assert (
            client.post(
                "/api/v1/auth/login", {"email": "absent@example.com", "password": "wrong"}, format="json"
            ).status_code
            == 400
        )
    assert (
        client.post(
            "/api/v1/auth/login", {"email": "absent@example.com", "password": "wrong"}, format="json"
        ).status_code
        == 429
    )
    cache.clear()
    unknown = client.post("/api/v1/auth/password-reset", {"email": "absent@example.com"}, format="json")
    assert unknown.status_code == 202
    user = CustomUser.objects.create_user("a@example.com", "LongPassphrase-739!", first_name="A", last_name="B")
    known = client.post("/api/v1/auth/password-reset", {"email": user.email}, format="json")
    assert known.status_code == 202
    assert known.data == unknown.data


@pytest.mark.django_db
def test_openapi_and_external_identity_constraint():
    client = APIClient()
    user = CustomUser.objects.create_user("a@example.com", "LongPassphrase-739!", first_name="A", last_name="B")
    client.force_authenticate(user=user)
    schema = client.get("/api/v1/schema/")
    assert schema.status_code == 200
    content = schema.content.decode()
    assert "/api/v1/auth/register" in content
    assert "first_name" in content
    assert "409" in content
    assert "sessionCookie" in content
    assert "field_errors" in content
    paths = schema.data["paths"]
    for path in ("/api/v1/auth/password-reset", "/api/v1/me/email-change"):
        responses = paths[path]["post"]["responses"]
        assert responses["202"]["content"]["application/json"]["schema"]["$ref"].endswith("/Message")
        for code in ("400", "403", "429"):
            assert responses[code]["content"]["application/json"]["schema"]["$ref"].endswith("/Error")
    role_responses = paths["/api/v1/me/roles"]["post"]["responses"]
    for code in ("400", "403", "409"):
        assert role_responses[code]["content"]["application/json"]["schema"]["$ref"].endswith("/Error")
    AuthIdentity.objects.create(user=user, provider="google", subject="subject-1")
    assert AuthIdentity.objects.filter(provider="google", subject="subject-1").count() == 1
    with pytest.raises(IntegrityError), transaction.atomic():
        AuthIdentity.objects.create(user=user, provider="google", subject="subject-1")
    # OAuth is deliberately unavailable until provider ownership can be verified.
    assert client.post("/api/v1/auth/google", {}, format="json").status_code == 404
    assert client.post("/api/v1/auth/identities", {}, format="json").status_code == 404


def test_missing_secret_fails_closed():
    env = os.environ.copy()
    env.pop("FOOTBY_SECRET_KEY", None)
    result = subprocess.run(
        [sys.executable, "-c", "import django; django.setup()"],
        env={**env, "DJANGO_SETTINGS_MODULE": "config.settings"},
        capture_output=True,
        text=True,
        check=False,
        cwd=os.path.dirname(os.path.dirname(__file__)),
    )
    assert result.returncode != 0
    assert "FOOTBY_SECRET_KEY must be configured" in result.stderr
