import pytest
from django.db import IntegrityError
from rest_framework.test import APIClient

from accounts.models import CustomUser, UserRole
from accounts.views import Conflict
from teams.models import Player, Team, TeamCoach, TeamEvent, TeamPlayer
from teams.services import (
    create_team,
    create_transfer,
    invite,
    leave_player,
    leave_team,
    resolve_invitation,
    resolve_transfer,
)


def coach(email):
    user = CustomUser.objects.create_user(
        email=email, password="StrongPassword!123", first_name="A", last_name="B", status="active"
    )
    UserRole.objects.create(user=user, role="coach")
    return user


def client(user):
    api = APIClient()
    api.force_authenticate(user=user)
    return api


@pytest.mark.django_db
def test_invitation_slots_and_rejection():
    owner, second, third = [coach(f"coach{i}@example.test") for i in range(3)]
    team = create_team(owner, {"name": "Team A"})
    rejected = invite(team.id, owner, third.email)
    resolve_invitation(rejected.id, third, "reject")
    assert not TeamCoach.objects.filter(team=team, coach=third, status="active").exists()
    row = invite(team.id, owner, second.email)
    assert invite(team.id, owner, second.email).id == row.id
    resolve_invitation(row.id, second, "accept")
    assert TeamCoach.objects.filter(team=team, status="active").count() == 2
    with pytest.raises(Conflict):
        resolve_invitation(row.id, second, "accept")
    with pytest.raises(Conflict):
        resolve_invitation(invite(team.id, owner, third.email).id, third, "accept")
    assert TeamCoach.objects.filter(team=team, role="assistant", status="active").count() == 1
    assert TeamCoach.objects.filter(team=team, role="primary", status="active").count() == 1


@pytest.mark.django_db
def test_assistant_permissions_and_transfer():
    owner, second, foreign = [coach(f"coach{i}@example.test") for i in range(3)]
    team = create_team(owner, {"name": "Team A"})
    resolve_invitation(invite(team.id, owner, second.email).id, second, "accept")
    assert client(second).patch(f"/api/v1/teams/{team.id}", {"name": "Changed"}, format="json").status_code == 200
    assert (
        client(second).post(f"/api/v1/teams/{team.id}/coach-invitations", {"email": foreign.email}).status_code == 403
    )
    assert (
        client(second)
        .post(f"/api/v1/teams/{team.id}/transfer-ownership", {"recipient_id": str(owner.id), "reason": "x"})
        .status_code
        == 403
    )
    assert client(second).post(f"/api/v1/teams/{team.id}/archive", {"reason": "x"}).status_code == 403
    assert client(foreign).get(f"/api/v1/teams/{team.id}/history").status_code == 404
    transfer = create_transfer(team.id, owner, second, "Requested")
    resolve_transfer(transfer.id, second, "accept")
    assert TeamCoach.objects.get(team=team, role="primary", status="active").coach == second
    assert TeamCoach.objects.get(team=team, role="assistant", status="active").coach == owner
    assert TeamCoach.objects.filter(team=team, status="ended").count() == 2
    assert TeamEvent.objects.filter(team=team, action="ownership_received", actor=second, reason="Requested").exists()


@pytest.mark.django_db
def test_leaving_preserves_history_and_restricts_last_primary():
    owner, foreign = [coach(f"coach{i}@example.test") for i in range(2)]
    team = create_team(owner, {"name": "Team A"})
    player = Player.objects.create()
    TeamPlayer.objects.create(team=team, player=player, added_by=owner, join_reason="Первичное вступление")
    joined = TeamEvent.objects.get(team=team, player=player, action="player_joined")
    assert joined.actor == owner and joined.reason == "Первичное вступление"
    leave_player(team.id, player.id, owner, "Left team")
    assert Player.objects.filter(pk=player.pk).exists()
    assert TeamPlayer.objects.filter(team=team, player=player, status="ended").exists()
    assert TeamEvent.objects.filter(team=team, player=player, action="player_left").exists()
    leave_team(team.id, owner, "Resigned")
    team.refresh_from_db()
    assert team.status == Team.Status.RESTRICTED
    assert team.retention_review_required_at is not None
    assert TeamEvent.objects.filter(team=team, action="retention_review_required").exists()
    assert TeamCoach.objects.filter(team=team, coach=owner, status="ended").exists()
    assert TeamEvent.objects.filter(team=team, action="coach_left").exists()
    assert client(owner).get(f"/api/v1/teams/{team.id}/history").status_code == 404
    assert client(foreign).get(f"/api/v1/teams/{team.id}/history").status_code == 404


@pytest.mark.django_db
def test_unique_active_role_constraint():
    owner, other = [coach(f"coach{i}@example.test") for i in range(2)]
    team = create_team(owner, {"name": "Team A"})
    with pytest.raises(IntegrityError):
        TeamCoach.objects.create(team=team, coach=other, role="primary")


@pytest.mark.django_db
def test_invitation_recipient_and_expiry():
    from datetime import timedelta

    from django.utils import timezone

    owner, recipient, foreign = [coach(f"checked{i}@example.test") for i in range(3)]
    team = create_team(owner, {"name": "Team A"})
    row = invite(team.id, owner, recipient.email)
    assert client(foreign).post(f"/api/v1/coach-invitations/{row.id}/accept").status_code == 404
    row.expires_at = timezone.now() - timedelta(seconds=1)
    row.save(update_fields=["expires_at"])
    assert client(recipient).post(f"/api/v1/coach-invitations/{row.id}/accept").data["status"] == "expired"
    assert not TeamCoach.objects.filter(team=team, coach=recipient, status="active").exists()
    assert client(recipient).post(f"/api/v1/coach-invitations/{row.id}/accept").status_code == 409


@pytest.mark.django_db
def test_player_join_has_reason_and_no_public_transfer():
    from django.core.exceptions import ValidationError

    owner = coach("join@example.test")
    first = create_team(owner, {"name": "First"})
    second = create_team(owner, {"name": "Second"})
    player = Player.objects.create()
    with pytest.raises(ValidationError):
        TeamPlayer.objects.create(team=first, player=player, added_by=owner, join_reason="")
    assert not TeamEvent.objects.filter(team=first, player=player).exists()
    TeamPlayer.objects.create(team=first, player=player, added_by=owner, join_reason="Первичное вступление")
    assert client(owner).post(f"/api/v1/teams/{second.id}/players", {"player_id": str(player.id)}).status_code == 405
    with pytest.raises(ValidationError):
        TeamPlayer.objects.create(team=second, player=player, added_by=owner, join_reason="Неутверждённый перевод")
    row = TeamPlayer.objects.get(team=first, player=player)
    row.team = second
    with pytest.raises(ValidationError):
        row.save()
    row.refresh_from_db()
    assert row.team_id == first.id
    with pytest.raises(ValidationError):
        TeamPlayer.objects.filter(pk=row.pk).update(team=second)
    with pytest.raises(ValidationError):
        TeamPlayer.objects.bulk_update([row], ["team"])
    other_player = Player.objects.create()
    row.player = other_player
    with pytest.raises(ValidationError):
        row.save()
    row.refresh_from_db()
    assert row.player_id == player.id
    with pytest.raises(ValidationError):
        TeamPlayer.objects.bulk_create([TeamPlayer(team=second, player=player, added_by=owner, join_reason="bulk")])
    with pytest.raises(ValidationError):
        TeamPlayer.objects.all().bulk_create(
            [TeamPlayer(team=second, player=player, added_by=owner, join_reason="bulk")]
        )
    assert TeamPlayer.objects.filter(player=player).count() == 1


@pytest.mark.django_db(transaction=True)
def test_parallel_acceptance_keeps_single_assistant():
    from concurrent.futures import ThreadPoolExecutor

    from django.db import close_old_connections, connection

    if connection.vendor != "postgresql":
        pytest.skip("Row-lock concurrency is verified with PostgreSQL integration")
    owner, first, second = [coach(f"parallel{i}@example.test") for i in range(3)]
    team = create_team(owner, {"name": "Parallel"})
    invitations = [invite(team.id, owner, person.email) for person in (first, second)]

    def accept(row, user):
        close_old_connections()
        try:
            resolve_invitation(row.id, user, "accept")
            return "accepted"
        except Conflict:
            return "conflict"
        finally:
            close_old_connections()

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(lambda pair: accept(*pair), zip(invitations, (first, second))))
    assert sorted(outcomes) == ["accepted", "conflict"]
    assert TeamCoach.objects.filter(team=team, role="assistant", status="active").count() == 1


@pytest.mark.django_db
def test_transfer_recipient_and_expiry():
    from datetime import timedelta

    from django.utils import timezone

    owner, assistant, foreign = [coach(f"transfer{i}@example.test") for i in range(3)]
    team = create_team(owner, {"name": "Transfer"})
    resolve_invitation(invite(team.id, owner, assistant.email).id, assistant, "accept")
    row = create_transfer(team.id, owner, assistant, "Change lead")
    assert client(foreign).post(f"/api/v1/ownership-transfers/{row.id}/accept").status_code == 404
    row.expires_at = timezone.now() - timedelta(seconds=1)
    row.save(update_fields=["expires_at"])
    assert client(assistant).post(f"/api/v1/ownership-transfers/{row.id}/accept").data["status"] == "expired"
    assert TeamCoach.objects.get(team=team, role="primary", status="active").coach == owner
    assert client(assistant).post(f"/api/v1/ownership-transfers/{row.id}/accept").status_code == 409


@pytest.mark.django_db
def test_restricted_and_archived_teams_reject_mutations():
    owner, assistant = [coach(f"limit{i}@example.test") for i in range(2)]
    team = create_team(owner, {"name": "Limit"})
    resolve_invitation(invite(team.id, owner, assistant.email).id, assistant, "accept")
    player = Player.objects.create()
    TeamPlayer.objects.create(team=team, player=player, added_by=owner, join_reason="Первичное вступление")
    leave_team(team.id, owner, "Resigned")
    assert client(assistant).patch(f"/api/v1/teams/{team.id}", {"name": "Unsafe"}).status_code == 403
    assert (
        client(assistant).post(f"/api/v1/teams/{team.id}/players/{player.id}/leave", {"reason": "Unsafe"}).status_code
        == 409
    )
    team.refresh_from_db()
    assert team.status == "restricted" and team.retention_review_required_at is not None
    assert TeamPlayer.objects.get(team=team, player=player).status == "active"

    archived = create_team(owner, {"name": "Archive"})
    archived_player = Player.objects.create()
    TeamPlayer.objects.create(team=archived, player=archived_player, added_by=owner, join_reason="Первичное вступление")
    assert client(owner).post(f"/api/v1/teams/{archived.id}/archive", {"reason": "Done"}).status_code == 204
    assert (
        client(owner)
        .post(f"/api/v1/teams/{archived.id}/players/{archived_player.id}/leave", {"reason": "Unsafe"})
        .status_code
        == 409
    )
    archived.refresh_from_db()
    assert archived.status == "archived"


@pytest.mark.django_db
def test_coach_workflow_openapi_request_schemas():
    from drf_spectacular.generators import SchemaGenerator

    schema = SchemaGenerator().get_schema(public=True)
    invite_schema = schema["paths"]["/api/v1/teams/{team_id}/coach-invitations"]["post"]["requestBody"]["content"][
        "application/json"
    ]["schema"]
    transfer_schema = schema["paths"]["/api/v1/teams/{team_id}/transfer-ownership"]["post"]["requestBody"]["content"][
        "application/json"
    ]["schema"]
    assert invite_schema["$ref"].endswith("/InvitationRequest")
    assert transfer_schema["$ref"].endswith("/TransferRequest")


@pytest.mark.django_db(transaction=True)
def test_parallel_patch_and_primary_leave_keeps_restricted():
    from concurrent.futures import ThreadPoolExecutor

    from django.db import close_old_connections, connection

    if connection.vendor != "postgresql":
        pytest.skip("Row-lock concurrency is verified with PostgreSQL integration")
    owner, assistant = [coach(f"patch{i}@example.test") for i in range(2)]
    team = create_team(owner, {"name": "Concurrent"})
    resolve_invitation(invite(team.id, owner, assistant.email).id, assistant, "accept")

    def patch():
        close_old_connections()
        try:
            return client(assistant).patch(f"/api/v1/teams/{team.id}", {"name": "Updated"}).status_code
        finally:
            close_old_connections()

    def leave():
        close_old_connections()
        try:
            leave_team(team.id, owner, "Resigned")
        finally:
            close_old_connections()

    with ThreadPoolExecutor(max_workers=2) as pool:
        patch_result = pool.submit(patch)
        leave_result = pool.submit(leave)
        assert patch_result.result() in (200, 403)
        leave_result.result()
    team.refresh_from_db()
    assert team.status == "restricted" and team.retention_review_required_at is not None
