from datetime import timedelta

import pytest
from django.core.cache import cache
from django.utils import timezone

from teams.models import CoachInvitation, TeamCoach, TeamEvent, TeamPlayer
from teams.services import create_team, invite
from tests.test_fe03 import child, client, coach


@pytest.mark.django_db
def test_fe04_recipient_bound_context_effective_expiry_duplicate_cancel_and_live_authority():
    cache.clear()
    owner, recipient, foreign = [coach(f"fe04-invite-{i}@example.test") for i in range(3)]
    api, incoming, other = client(owner), client(recipient), client(foreign)
    team = create_team(owner, {"name": "Only invited team"})
    url = f"/api/v1/teams/{team.pk}/coach-invitations"
    row = api.post(url, {"email": recipient.email}, format="json")
    assert row.status_code == 201
    invitation_id = row.data["id"]
    assert api.post(url, {"email": recipient.email}, format="json").data["id"] == invitation_id
    assert CoachInvitation.objects.filter(team=team, status="pending").count() == 1
    assert incoming.get(f"/api/v1/teams/{team.pk}").status_code == 404
    detail = incoming.get(f"/api/v1/coach-invitations/{invitation_id}")
    assert detail.status_code == 200 and detail.data["team_name"] == team.name and detail.data["role"] == "assistant"
    assert detail.data["can_decide"] is True
    assert api.get(f"/api/v1/coach-invitations/{invitation_id}").data["can_decide"] is False
    assert "players" not in detail.data and "reason" not in detail.data
    assert other.get(f"/api/v1/coach-invitations/{invitation_id}").status_code == 404
    assert other.post(f"/api/v1/coach-invitations/{invitation_id}/accept").status_code == 404
    assert api.post(f"/api/v1/coach-invitations/{invitation_id}/cancel").data["status"] == "cancelled"
    assert incoming.post(f"/api/v1/coach-invitations/{invitation_id}/accept").status_code == 409
    assert incoming.get("/api/v1/me/coach-invitations").data["results"][0]["status"] == "cancelled"
    row = invite(team.pk, owner, recipient.email)
    row.expires_at = timezone.now() - timedelta(seconds=1)
    row.save(update_fields=["expires_at"])
    assert incoming.get(f"/api/v1/coach-invitations/{row.pk}").data["status"] == "expired"
    assert api.get(url).data["results"][0]["status"] == "expired"
    assert incoming.post(f"/api/v1/coach-invitations/{row.pk}/accept").data["status"] == "expired"
    row = invite(team.pk, owner, recipient.email)
    # The issuer's global authority can disappear while a still-active team exists.
    owner.roles.filter(role="coach").delete()
    assert incoming.post(f"/api/v1/coach-invitations/{row.pk}/accept").status_code == 409
    assert not TeamCoach.objects.filter(team=team, coach=recipient, status="active").exists()


@pytest.mark.django_db
def test_fe04_transfer_decisions_change_only_roles_and_preserve_children_history():
    cache.clear()
    owner, recipient, foreign = [coach(f"fe04-transfer-{i}@example.test") for i in range(3)]
    team = create_team(owner, {"name": "Transfer team"})
    player = child(team, owner, "Retained child")
    api, incoming, other = client(owner), client(recipient), client(foreign)
    invitation = invite(team.pk, owner, recipient.email)
    assert incoming.post(f"/api/v1/coach-invitations/{invitation.pk}/accept").data["status"] == "accepted"
    assert incoming.get(f"/api/v1/teams/{team.pk}").data["role"] == "assistant"
    url = f"/api/v1/teams/{team.pk}/transfer-ownership"
    payload = {"recipient_id": str(recipient.pk), "reason": "Documented handover"}

    def propose():
        response = api.post(url, payload, format="json")
        assert response.status_code == 201
        return response.data["id"]

    row = propose()
    assert api.post(url, payload, format="json").status_code == 409
    detail = incoming.get(f"/api/v1/ownership-transfers/{row}").data
    assert detail["team_name"] == team.name and detail["can_decide"] is True
    assert api.get(f"/api/v1/ownership-transfers/{row}").data["can_decide"] is False
    assert other.get(f"/api/v1/ownership-transfers/{row}").status_code == 404
    assert incoming.post(f"/api/v1/ownership-transfers/{row}/reject").data["status"] == "rejected"
    assert api.get(url).data["results"][0]["status"] == "rejected"
    assert TeamCoach.objects.get(team=team, role="primary", status="active").coach == owner
    assert TeamPlayer.objects.filter(team=team, player=player, status="active").count() == 1
    row = propose()
    assert api.post(f"/api/v1/ownership-transfers/{row}/cancel").data["status"] == "cancelled"
    assert incoming.post(f"/api/v1/ownership-transfers/{row}/accept").status_code == 409
    row = propose()
    assert incoming.post(f"/api/v1/ownership-transfers/{row}/accept").data["status"] == "accepted"
    assert incoming.get(f"/api/v1/teams/{team.pk}").data["role"] == "primary"
    assert api.get(f"/api/v1/teams/{team.pk}").data["role"] == "assistant"
    assert TeamEvent.objects.filter(team=team, action="ownership_received").count() == 1
    assert TeamEvent.objects.filter(team=team, action="ownership_transferred").count() == 1
    assert TeamPlayer.objects.filter(team=team, player=player, status="active").count() == 1
    assert api.post(url, payload, format="json").status_code == 403


@pytest.mark.django_db
@pytest.mark.parametrize("withdraw", ["owner", "recipient"])
def test_fe04_transfer_revalidates_both_global_coach_roles(withdraw):
    owner, recipient = [coach(f"fe04-global-{withdraw}-{i}@example.test") for i in range(2)]
    team = create_team(owner, {"name": "Global authority"})
    player = child(team, owner, "Retained authority child")
    from teams.services import create_transfer, resolve_invitation

    resolve_invitation(invite(team.pk, owner, recipient.email).pk, recipient, "accept")
    row = create_transfer(team.pk, owner, recipient, "Synthetic authority case")
    actor = owner if withdraw == "owner" else recipient
    actor.roles.filter(role="coach").delete()
    response = client(recipient).post(f"/api/v1/ownership-transfers/{row.pk}/accept")
    assert response.status_code == (409 if withdraw == "owner" else 403)
    assert TeamCoach.objects.get(team=team, status="active", role="primary").coach_id == owner.pk
    row.refresh_from_db()
    assert row.status == "pending"
    assert not TeamEvent.objects.filter(team=team, action="ownership_received").exists()
    assert TeamPlayer.objects.filter(team=team, player=player, status="active").count() == 1
