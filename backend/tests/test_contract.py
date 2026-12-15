"""BE07 synthetic data, real HTTP contracts and real BE02–06 access adapters."""

from datetime import timedelta

import pytest
from django.core import mail
from django.core.cache import cache
from django.utils import timezone
from drf_spectacular.generators import SchemaGenerator
from drf_spectacular.validation import validate_schema
from rest_framework.test import APIClient

from accounts.models import CustomUser
from parent_access.models import AccessEvidence, CoachDirectory, ParentPlayer
from players.models import ProcessingBasis, private_storage
from privacy.models import ProcessingBasis as PrivacyBasis
from tests.test_assessments import methodology
from tests.test_players import image_upload

PASSWORD = "Synthetic-password-739!"


def post(client, url, data=None, expected=200):
    token = client.get("/api/v1/auth/csrf").data["csrfToken"]
    response = client.post(url, data or {}, format="json", HTTP_X_CSRFTOKEN=token)
    assert response.status_code == expected, response.data
    return response.data


def register(email, role):
    cache.clear()
    client = APIClient(enforce_csrf_checks=True)
    user = post(
        client,
        "/api/v1/auth/register",
        {"email": email, "password": PASSWORD, "first_name": "Synthetic", "last_name": "Adult"},
        201,
    )
    from urllib.parse import parse_qs, urlsplit

    token = parse_qs(urlsplit(mail.outbox[-1].body.split()[-1]).fragment)["token"][0]
    post(client, "/api/v1/auth/verify-email", {"token": token})
    post(client, "/api/v1/auth/login", {"email": email, "password": PASSWORD})
    post(client, "/api/v1/me/roles", {"role": role}, 201)
    return client, CustomUser.objects.get(pk=user["id"])


@pytest.fixture
def world(db, settings, tmp_path, monkeypatch):
    monkeypatch.setattr(private_storage, "location", str(tmp_path))
    coach, coach_user = register("contract-coach@example.test", "coach")
    parent, parent_user = register("contract-parent@example.test", "parent")
    other, other_user = register("contract-other@example.test", "coach")
    assistant, assistant_user = register("contract-assistant@example.test", "coach")
    stranger, _ = register("contract-stranger@example.test", "parent")
    admin = CustomUser.objects.create_superuser("contract-admin@example.test", PASSWORD)
    team = post(coach, "/api/v1/teams", {"name": "Synthetic U12"}, 201)["id"]
    invitation = post(coach, f"/api/v1/teams/{team}/coach-invitations", {"email": assistant_user.email}, 201)
    post(assistant, f"/api/v1/coach-invitations/{invitation['id']}/accept")
    basis = ProcessingBasis.objects.create(
        team_id=team,
        purpose="profile",
        basis_type="synthetic-test",
        document_version="test",
        approved_by=admin,
        evidence_reference="test-only",
        valid_from=timezone.now(),
    )
    player = post(
        coach,
        "/api/v1/players",
        {
            "team_id": team,
            "basis_id": str(basis.pk),
            "first_name": "Synthetic",
            "last_name": "Child",
            "birth_date": "2015-06-15",
        },
        201,
    )["id"]
    for purpose in ["assessment", "photo"]:
        ProcessingBasis.objects.create(
            team_id=team,
            player_id=player,
            purpose=purpose,
            basis_type="synthetic-test",
            document_version="test",
            approved_by=admin,
            evidence_reference="test-only",
            valid_from=timezone.now(),
        )
    token = coach.get("/api/v1/auth/csrf").data["csrfToken"]
    uploaded = coach.post(
        f"/api/v1/players/{player}/photo", {"file": image_upload()}, format="multipart", HTTP_X_CSRFTOKEN=token
    )
    assert uploaded.status_code == 201, uploaded.data
    asset = uploaded.data["id"]
    evidence = AccessEvidence.objects.create(
        parent=parent_user,
        team_id=team,
        player_id=player,
        verification="synthetic-operator-reference",
        basis="synthetic-test-basis",
        scope=["profile", "assessments", "media"],
        verified_by=admin,
        expires_at=timezone.now() + timedelta(days=30),
    )
    CoachDirectory.objects.create(coach=coach_user, listed=True, approved_by=admin)
    version, protocol = methodology(admin)
    assessment = post(
        coach,
        f"/api/v1/players/{player}/assessments",
        {
            "team_id": team,
            "version": str(version.pk),
            "tested_on": "2026-06-14",
            "metrics": [
                {"protocol": protocol.pk, "status": "measured", "raw_values": {"successful": 16, "attempts": 20}}
            ],
        },
        201,
    )
    return locals()


def approve(w):
    request = post(w["parent"], "/api/v1/access-requests", {"target_coach": str(w["coach_user"].pk)}, 201)
    post(w["coach"], f"/api/v1/access-requests/{request['id']}/approve", {"evidence_id": str(w["evidence"].pk)})
    return ParentPlayer.objects.get(parent=w["parent_user"])


def test_end_to_end(world):
    w = world
    player, asset, assessment = w["player"], w["asset"], w["assessment"]
    parent, coach = w["parent"], w["coach"]
    assert parent.get(f"/api/v1/players/{player}").status_code == 404
    grant = approve(w)
    assert parent.get("/api/v1/me/children").data["count"] == 1
    assert parent.get(f"/api/v1/players/{player}").status_code == 200
    assert parent.get(f"/api/v1/assessments/{assessment['id']}").status_code == 404  # draft
    published = post(coach, f"/api/v1/assessments/{assessment['id']}/publish")
    assert float(published["metrics"][0]["result"]) == 80
    assert parent.get(f"/api/v1/assessments/{assessment['id']}").status_code == 200
    media = parent.get(f"/api/v1/media/{asset}")
    assert media.status_code == 200
    assert b"".join(media.streaming_content).startswith(b"\x89PNG")
    post(coach, f"/api/v1/parent-access/{grant.pk}/revoke", {"reason": "Synthetic revocation"})
    assert parent.get("/api/v1/me/children").data["count"] == 0
    assert parent.get("/api/v1/access-notifications").data["count"] == 0
    for url in [f"/api/v1/players/{player}", f"/api/v1/assessments/{assessment['id']}", f"/api/v1/media/{asset}"]:
        response = parent.get(url)
        assert response.status_code in (403, 404)
        assert "no-store" in response["Cache-Control"]
        assert set(response.data) == {"code", "message", "field_errors"}


def test_negative_matrix(world):
    w = world
    grant = approve(w)
    player, team, asset = w["player"], w["team"], w["asset"]
    for actor in [APIClient(), w["other"], w["stranger"]]:
        for path in [
            f"/players/{player}",
            f"/teams/{team}/players",
            f"/media/{asset}",
            f"/assessments/{w['assessment']['id']}",
        ]:
            assert actor.get("/api/v1" + path).status_code in (403, 404)
    assert w["assistant"].get(f"/api/v1/players/{player}").status_code == 200
    assert w["assistant"].get(f"/api/v1/players/{player}/parent-access?team_id={team}").status_code == 403
    post(w["assistant"], f"/api/v1/parent-access/{grant.pk}/revoke", {"reason": "unauthorized"}, 403)
    post(w["assistant"], f"/api/v1/teams/{team}/coach-invitations", {"email": "other@example.test"}, 403)
    assert w["coach"].get(f"/api/v1/players/{player}/parent-access?team_id={team}").data["count"] == 1
    post(w["coach"], f"/api/v1/players/{player}", {"owner": str(w["other_user"].pk)}, 405)
    for payload in [
        {"owner": str(w["other_user"].pk)},
        {"status": "disabled"},
        {"first_name": "Valid", "role": "coach"},
    ]:
        token = w["coach"].get("/api/v1/auth/csrf").data["csrfToken"]
        assert (
            w["coach"].patch(f"/api/v1/players/{player}", payload, format="json", HTTP_X_CSRFTOKEN=token).status_code
            == 400
        )
    # Revoked BE06 record must not fall back to the older BE03 authority.
    PrivacyBasis.objects.create(
        subject_id=player,
        scope_id=team,
        purpose="profile",
        kind="other",
        document_version="synthetic",
        reference="synthetic",
        valid_until=timezone.now() + timedelta(days=1),
        review_at=timezone.now() + timedelta(days=1),
        recorded_by=w["admin"],
        revoked_at=timezone.now(),
    )
    for actor in [w["coach"], w["assistant"], w["parent"]]:
        assert actor.get(f"/api/v1/players/{player}").status_code == 404
        assert actor.get(f"/api/v1/media/{asset}").status_code == 404
    assert w["coach"].get(f"/api/v1/teams/{team}/players").data["count"] == 0
    assert w["parent"].get("/api/v1/me/children").data["count"] == 0


@pytest.mark.django_db
def test_csrf_and_error_envelope():
    c = APIClient(enforce_csrf_checks=True)
    response = c.post("/api/v1/auth/login", {"email": "synthetic@example.test", "password": "test"}, format="json")
    assert response.status_code == 403
    assert set(response.json()) == {"code", "message", "field_errors"}
    assert c.get("/api/v1/unknown").json()["code"] == "not_found"
    response = c.get("/api/v1/me")
    assert response.status_code == 403
    assert "no-store" in response["Cache-Control"]


@pytest.mark.django_db
def test_openapi_contract():
    schema = SchemaGenerator().get_schema(public=True)
    validate_schema(schema)
    from pathlib import Path

    import yaml

    assert yaml.safe_load((Path(__file__).parents[2] / "docs/openapi.yaml").read_text()) == schema
    assert len(schema["paths"]) >= 55
    media = schema["paths"]["/api/v1/media/{asset_id}"]["get"]["responses"]["200"]["content"]
    assert set(media) == {"image/png", "image/jpeg"}
    for path, methods in schema["paths"].items():
        if path == "/api/v1/schema/":
            continue
        for method, operation in methods.items():
            assert operation.get("x-permissions"), (path, method)
            assert "403" in operation["responses"] and "500" in operation["responses"], path
            assert any(code.startswith("2") for code in operation["responses"]), path
            if method == "get":
                assert "requestBody" not in operation
            for code, response in operation["responses"].items():
                if code == "204":
                    assert "content" not in response
                else:
                    assert "content" in response, (path, method, code)
    for path in [
        "/api/v1/teams",
        "/api/v1/teams/{team_id}/players",
        "/api/v1/teams/{team_id}/memberships",
        "/api/v1/access-requests",
        "/api/v1/notifications",
    ]:
        ref = schema["paths"][path]["get"]["responses"]["200"]["content"]["application/json"]["schema"]["$ref"]
        assert "Paginated" in ref, path
    assert "requestBody" not in schema["paths"]["/api/v1/assessments/{id}/publish"]["post"]


@pytest.mark.django_db
def test_malformed_resource_ids():
    user = CustomUser.objects.create_user("uuid@example.test", status="active")
    c = APIClient()
    c.force_authenticate(user)
    for value in ["-" * 36, "a" * 36, "not-a-uuid"]:
        assert c.get(f"/api/v1/access-requests/{value}").status_code == 404
        assert c.post(f"/api/v1/parent-access/{value}/revoke", {"reason": "test"}, format="json").status_code == 404
