from datetime import timedelta
from io import BytesIO

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from PIL import Image

from players.models import FileAsset, PlayerDraft, ProcessingBasis
from privacy.models import ProcessingBasis as PrivacyBasis
from teams.models import Player, TeamPlayer
from tests.test_contract import approve

pytest_plugins = ["tests.test_contract"]
from tests.test_fe03 import client, coach
from tests.test_players import basis


@pytest.mark.django_db
def test_fe05_anonymous_reload_and_current_team_basis_selection():
    owner, other = coach("fe05-owner@example.test"), coach("fe05-other@example.test")
    from teams.services import create_team

    team = create_team(owner, {"name": "Create team"})
    foreign = create_team(other, {"name": "Foreign team"})
    api = client(owner)
    payload = {
        "team_id": str(team.pk),
        "basis_id": "00000000-0000-0000-0000-000000000001",
        "first_name": "Synthetic",
        "last_name": "Child",
        "birth_date": "2015-06-15",
    }
    assert api.post("/api/v1/players", payload, format="json").status_code == 400
    assert Player.objects.count() == 0
    draft = api.post(
        "/api/v1/player-drafts",
        {
            "team": str(team.pk),
            "age_group": "U12",
            "first_name": "FORBIDDEN NAME",
            "birth_date": "2015-06-15",
            "photo": "FORBIDDEN PHOTO",
        },
        format="json",
    )
    assert draft.status_code == 201
    reread = api.get("/api/v1/player-drafts/" + draft.data["id"])
    assert reread.status_code == 200 and set(reread.data) == {"id", "team", "age_group", "position_group", "created_at"}
    assert "FORBIDDEN" not in str(reread.data)
    assert api.get(f"/api/v1/player-drafts?team_id={team.pk}").data["count"] == 1
    assert client(other).get("/api/v1/player-drafts/" + draft.data["id"]).status_code == 404
    assert not hasattr(PlayerDraft.objects.get(), "first_name")
    assert api.get(f"/api/v1/teams/{team.pk}/player-bases").data["results"] == []
    valid = basis(team, owner, "profile")
    expired = basis(team, owner, "profile")
    expired.expires_at = timezone.now() - timedelta(seconds=1)
    expired.save()
    basis(foreign, other, "profile")
    rows = api.get(f"/api/v1/teams/{team.pk}/player-bases").data["results"]
    assert [str(row["id"]) for row in rows] == [str(valid.pk)]
    assert set(rows[0]) == {"id", "purpose", "basis_type", "document_version", "expires_at"}
    payload["basis_id"] = str(valid.pk)
    payload["birth_date"] = "2999-01-01"
    assert api.post("/api/v1/players", payload, format="json").status_code == 400
    payload["birth_date"] = "2015-06-15"
    created = api.post("/api/v1/players", payload, format="json")
    assert created.status_code == 201 and created.data["positions"] == []
    assert api.post("/api/v1/players", payload, format="json").status_code == 400
    assert api.get(f"/api/v1/teams/{team.pk}/player-bases").data["results"] == []
    assert TeamPlayer.objects.filter(team=team, player_id=created.data["id"]).count() == 1


def test_fe05_parent_read_allowed_but_edits_and_foreign_photos_denied(world):
    w = world
    approve(w)
    player, team = w["player"], w["team"]
    parent, coach_api, other = w["parent"], w["coach"], w["other"]
    parent_token = parent.get("/api/v1/auth/csrf").data["csrfToken"]
    assert parent.get(f"/api/v1/players/{player}").status_code == 200
    assert (
        parent.patch(
            f"/api/v1/players/{player}",
            {"hobbies": "Forbidden parent edit"},
            format="json",
            HTTP_X_CSRFTOKEN=parent_token,
        ).status_code
        == 404
    )
    assert (
        parent.patch(
            f"/api/v1/teams/{team}/players/{player}",
            {"hobbies": "Forbidden parent edit"},
            format="json",
            HTTP_X_CSRFTOKEN=parent_token,
        ).status_code
        == 403
    )
    assert parent.post(f"/api/v1/players/{player}/photo", HTTP_X_CSRFTOKEN=parent_token).status_code == 404
    assert other.get(f"/api/v1/teams/{team}/players/{player}").status_code == 404
    assert other.get(f"/api/v1/media/{w['asset']}").status_code == 404
    count = w["assessment"]["id"]
    token = coach_api.get("/api/v1/auth/csrf").data["csrfToken"]
    updated = coach_api.patch(
        f"/api/v1/teams/{team}/players/{player}",
        {"hobbies": "Synthetic hobby", "positions": [], "preferred_foot": "both"},
        format="json",
        HTTP_X_CSRFTOKEN=token,
    )
    assert (
        updated.status_code == 200 and updated.data["hobbies"] == "Synthetic hobby" and updated.data["positions"] == []
    )
    assert coach_api.get(f"/api/v1/assessments/{count}").data["metrics"][0]["raw_values"] == {
        "successful": 16,
        "attempts": 20,
    }
    w["coach_user"].roles.filter(role="coach").delete()
    assert coach_api.get(f"/api/v1/players/{player}").status_code == 404
    assert (
        coach_api.patch(
            f"/api/v1/players/{player}", {"hobbies": "Revoked role"}, format="json", HTTP_X_CSRFTOKEN=token
        ).status_code
        == 404
    )
    assert coach_api.get(f"/api/v1/media/{w['asset']}").status_code == 404


def test_fe05_scoped_photo_metadata_sanitization_and_purpose_withdrawal(world):
    w = world
    player, team = w["player"], w["team"]
    api = w["coach"]
    token = api.get("/api/v1/auth/csrf").data["csrfToken"]
    image = Image.new("RGB", (5, 5), "blue")
    exif = Image.Exif()
    exif[0x010E] = "Synthetic private camera metadata"
    data = BytesIO()
    image.save(data, format="JPEG", exif=exif)
    response = api.post(
        f"/api/v1/teams/{team}/players/{player}/photo",
        {"file": SimpleUploadedFile("camera.jpg", data.getvalue(), content_type="image/jpeg")},
        format="multipart",
        HTTP_X_CSRFTOKEN=token,
    )
    assert response.status_code == 201
    asset = FileAsset.objects.get(pk=response.data["id"])
    assert asset.content_type == "image/png"
    with asset.file.open("rb") as raw:
        clean = Image.open(raw)
        assert not clean.getexif() and "exif" not in clean.info
    card = api.get(f"/api/v1/teams/{team}/players/{player}").data
    assert card["photo_id"] == str(asset.pk) and card["can_photo"] is True
    legal = PrivacyBasis.objects.create(
        subject_id=player,
        scope_id=team,
        purpose="photo",
        kind="other",
        document_version="synthetic-test",
        reference="synthetic-operator-only",
        recorded_by=w["admin"],
        valid_until=timezone.now() + timedelta(days=1),
        review_at=timezone.now() + timedelta(days=1),
    )
    legal.revoked_at = timezone.now()
    legal.save()
    card = api.get(f"/api/v1/teams/{team}/players/{player}").data
    assert card["can_photo"] is False and card["photo_id"] is None
    assert api.get(f"/api/v1/media/{asset.pk}").status_code == 404
    assert (
        api.post(
            f"/api/v1/teams/{team}/players/{player}/photo",
            {"file": SimpleUploadedFile("camera.jpg", data.getvalue(), content_type="image/jpeg")},
            format="multipart",
            HTTP_X_CSRFTOKEN=token,
        ).status_code
        == 404
    )
    assert ProcessingBasis.objects.filter(player_id=player, purpose="profile", status="approved").exists()


@pytest.mark.django_db
def test_fe05_consent_basis_requires_matching_current_verified_representative():
    from players.models import Consent, RepresentativeVerification
    from teams.services import create_team

    owner, parent, other = [coach(f"fe05-proof-{i}@example.test") for i in range(3)]
    team = create_team(owner, {"name": "Verified proof"})
    now = timezone.now()
    proof = RepresentativeVerification.objects.create(
        representative=other, status="verified", verified_at=now, evidence_reference="synthetic-reviewed-proof"
    )
    consent = Consent.objects.create(
        purpose="profile",
        document_version="test-v1",
        granted_by=parent,
        verification=proof,
        granted_at=now,
        evidence_reference="synthetic-consent",
    )
    legal = basis(team, owner, "profile")
    legal.basis_type = "consent"
    legal.consent = consent
    legal.save()
    api = client(owner)
    url = f"/api/v1/teams/{team.pk}/player-bases"
    assert api.get(url).data["results"] == []
    payload = {
        "team_id": str(team.pk),
        "basis_id": str(legal.pk),
        "first_name": "Synthetic",
        "last_name": "Child",
        "birth_date": "2015-06-15",
    }
    assert api.post("/api/v1/players", payload, format="json").status_code == 400
    proof.representative = parent
    proof.save()
    assert api.get(url).data["count"] == 1
    consent.revoked_at = now
    consent.status = "revoked"
    consent.save()
    assert api.get(url).data["results"] == []
    assert api.post("/api/v1/players", payload, format="json").status_code == 400
    assert Player.objects.count() == 0
