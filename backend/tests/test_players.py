from datetime import timedelta
from io import BytesIO

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from PIL import Image
from rest_framework.test import APIClient

from accounts.models import CustomUser, UserRole
from players.models import FileAsset, PlayerDraft, ProcessingBasis, TeamLinkApproval, private_storage
from players.services import link_player_to_team
from teams.models import Player, Team, TeamCoach, TeamPlayer


@pytest.fixture
def setup_team(tmp_path, monkeypatch):
    monkeypatch.setattr(private_storage, "location", str(tmp_path))
    coach = CustomUser.objects.create_user("coach@example.test", "TestPass123!", status="active")
    UserRole.objects.create(user=coach, role="coach")
    outsider = CustomUser.objects.create_user("other@example.test", "TestPass123!", status="active")
    team = Team.objects.create(name="Test")
    TeamCoach.objects.create(team=team, coach=coach, role="primary")
    client = APIClient()
    client.force_authenticate(coach)
    return coach, outsider, team, client


def basis(team, actor, purpose, player=None):
    return ProcessingBasis.objects.create(
        team=team,
        player=player,
        purpose=purpose,
        basis_type="test-approved",
        document_version="test-v1",
        approved_by=actor,
        evidence_reference="synthetic",
        valid_from=timezone.now() - timedelta(days=1),
    )


def image_upload():
    data = BytesIO()
    Image.new("RGB", (2, 2), "red").save(data, format="PNG")
    return SimpleUploadedFile("photo.png", data.getvalue(), content_type="image/png")


@pytest.mark.django_db
def test_basis_required_and_draft_allowlist(setup_team):
    coach, _, team, client = setup_team
    payload = {
        "team_id": str(team.id),
        "basis_id": "00000000-0000-0000-0000-000000000001",
        "first_name": "Test",
        "last_name": "Child",
        "birth_date": "2015-01-01",
    }
    assert client.post("/api/v1/players", payload).status_code == 400
    assert Player.objects.count() == 0
    draft = client.post(
        "/api/v1/player-drafts",
        {
            "team": str(team.id),
            "age_group": "U12",
            "first_name": "Hidden",
            "birth_date": "2015-01-01",
            "photo": "secret",
        },
    )
    assert draft.status_code == 201
    assert "first_name" not in str(draft.data)
    saved = PlayerDraft.objects.get()
    assert saved.age_group == "U12"
    assert client.post("/api/v1/player-drafts", {"team": str(team.id), "age_group": "Test Child"}).status_code == 400
    assert not hasattr(saved, "first_name")
    valid = basis(team, coach, "profile")
    payload["basis_id"] = str(valid.id)
    created = client.post("/api/v1/players", payload)
    assert created.status_code == 201
    assert TeamPlayer.objects.filter(player_id=created.data["id"], team=team).exists()


@pytest.mark.django_db
def test_photo_revocation_validation_and_team_scope(setup_team):
    coach, outsider, team, client = setup_team
    profile = basis(team, coach, "profile")
    created = client.post(
        "/api/v1/players",
        {
            "team_id": str(team.id),
            "basis_id": str(profile.id),
            "first_name": "Test",
            "last_name": "Child",
            "birth_date": "2015-01-01",
        },
    )
    player_id = created.data["id"]
    photo_basis = basis(team, coach, "photo", Player.objects.get(id=player_id))
    url = f"/api/v1/players/{player_id}/photo"
    assert (
        client.post(
            url, {"file": SimpleUploadedFile("bad.png", b"not an image", content_type="image/png")}, format="multipart"
        ).status_code
        == 400
    )
    assert (
        client.post(
            url,
            {"file": SimpleUploadedFile("large.png", b"x" * (5 * 1024 * 1024 + 1), content_type="image/png")},
            format="multipart",
        ).status_code
        == 400
    )
    uploaded = client.post(url, {"file": image_upload()}, format="multipart")
    assert uploaded.status_code == 201
    media_url = f"/api/v1/media/{uploaded.data['id']}"
    assert client.get(media_url).status_code == 200
    other_client = APIClient()
    other_client.force_authenticate(outsider)
    assert other_client.get(media_url).status_code == 404
    photo_basis.revoked_at = timezone.now()
    photo_basis.status = "revoked"
    photo_basis.save()
    assert client.get(media_url).status_code == 404
    assert FileAsset.objects.count() == 1


@pytest.mark.django_db
def test_existing_player_cannot_be_joined_to_another_team_via_api(setup_team):
    coach, _, team, client = setup_team
    b = basis(team, coach, "profile")
    created = client.post(
        "/api/v1/players",
        {
            "team_id": str(team.id),
            "basis_id": str(b.id),
            "first_name": "Test",
            "last_name": "Child",
            "birth_date": "2015-01-01",
        },
    )
    player_id = created.data["id"]
    other = Team.objects.create(name="Other")
    TeamCoach.objects.create(team=other, coach=coach, role="primary")
    response = client.post(
        "/api/v1/players",
        {
            "team_id": str(other.id),
            "basis_id": str(b.id),
            "player_id": player_id,
            "first_name": "Test",
            "last_name": "Child",
            "birth_date": "2015-01-01",
        },
    )
    assert response.status_code == 400
    assert TeamPlayer.objects.filter(player_id=player_id).count() == 1


@pytest.mark.django_db
def test_controlled_second_membership_keeps_id_and_history(setup_team):
    coach, _, source, client = setup_team
    first_basis = basis(source, coach, "profile")
    created = client.post(
        "/api/v1/players",
        {
            "team_id": str(source.id),
            "basis_id": str(first_basis.id),
            "first_name": "Test",
            "last_name": "Child",
            "birth_date": "2015-01-01",
        },
    )
    player = Player.objects.get(id=created.data["id"])
    target = Team.objects.create(name="Target")
    TeamCoach.objects.create(team=target, coach=coach, role="primary")
    basis(target, coach, "profile", player)
    coach.is_staff = True
    coach.save(update_fields=["is_staff"])
    approval = TeamLinkApproval.objects.create(
        player=player,
        source_team=source,
        target_team=target,
        approved_by=coach,
        evidence_reference="synthetic approval",
        approved_at=timezone.now(),
    )
    linked = link_player_to_team(approval.id, coach)
    assert linked.player_id == player.id
    assert TeamPlayer.objects.filter(player=player).count() == 2
    assert TeamPlayer.objects.get(team=source, player=player).left_at is None
    assert client.patch(f"/api/v1/players/{player.id}", {"first_name": "Changed"}).status_code == 403


@pytest.mark.django_db
def test_consent_basis_requires_current_consent(setup_team):
    coach, _, team, client = setup_team
    b = basis(team, coach, "profile")
    b.basis_type = "consent"
    b.save(update_fields=["basis_type"])
    payload = {
        "team_id": str(team.id),
        "basis_id": str(b.id),
        "first_name": "Test",
        "last_name": "Child",
        "birth_date": "2015-01-01",
    }
    assert client.post("/api/v1/players", payload).status_code == 400
    assert Player.objects.count() == 0


@pytest.mark.django_db
def test_photo_upload_uses_team_with_photo_basis(setup_team):
    coach, _, first, client = setup_team
    b = basis(first, coach, "profile")
    created = client.post(
        "/api/v1/players",
        {
            "team_id": str(first.id),
            "basis_id": str(b.id),
            "first_name": "Test",
            "last_name": "Child",
            "birth_date": "2015-01-01",
        },
    )
    player = Player.objects.get(id=created.data["id"])
    second = Team.objects.create(name="Second")
    TeamCoach.objects.create(team=second, coach=coach, role="primary")
    coach.is_staff = True
    coach.save(update_fields=["is_staff"])
    approval = TeamLinkApproval.objects.create(
        player=player,
        source_team=first,
        target_team=second,
        approved_by=coach,
        evidence_reference="synthetic approval",
        approved_at=timezone.now(),
    )
    basis(second, coach, "profile", player)
    link_player_to_team(approval.id, coach)
    basis(second, coach, "profile", player)
    basis(second, coach, "photo", player)
    uploaded = client.post(f"/api/v1/players/{player.id}/photo", {"file": image_upload()}, format="multipart")
    assert uploaded.status_code == 201
    assert FileAsset.objects.get(id=uploaded.data["id"]).team_id == second.id


@pytest.mark.django_db
def test_team_list_and_history_hide_player_after_basis_revoked(setup_team):
    coach, _, team, client = setup_team
    b = basis(team, coach, "profile")
    created = client.post(
        "/api/v1/players",
        {
            "team_id": str(team.id),
            "basis_id": str(b.id),
            "first_name": "Test",
            "last_name": "Child",
            "birth_date": "2015-01-01",
        },
    )
    player_id = created.data["id"]
    assert any(x["player_id"] == player_id for x in client.get(f"/api/v1/teams/{team.id}/players").data["results"])
    b.status = "revoked"
    b.revoked_at = timezone.now()
    b.save(update_fields=["status", "revoked_at"])
    assert client.get(f"/api/v1/players/{player_id}").status_code == 404
    assert not any(x["player_id"] == player_id for x in client.get(f"/api/v1/teams/{team.id}/players").data["results"])
    assert not any(x["player_id"] == player_id for x in client.get(f"/api/v1/teams/{team.id}/history").data["results"])
