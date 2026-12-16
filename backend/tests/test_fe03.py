from datetime import date, timedelta
from decimal import Decimal

import pytest
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import CoachProfile, CustomUser, ParentProfile, UserRole
from assessments.models import Assessment, AssessmentMetric
from parent_access.models import PlayerAccessRequest
from players.models import ProcessingBasis
from teams.models import Player, Team, TeamCoach, TeamEvent, TeamPlayer
from teams.services import create_team, invite, resolve_invitation
from tests.test_assessments import methodology


def coach(email):
    user = CustomUser.objects.create_user(
        email, "Synthetic-Only-583!", first_name="Synthetic", last_name=email.split("@")[0], status="active"
    )
    UserRole.objects.create(user=user, role="coach")
    CoachProfile.objects.create(user=user)
    return user


def client(user):
    api = APIClient()
    assert api.login(email=user.email, password="Synthetic-Only-583!")
    return api


def basis(team, actor, player, purpose="profile"):
    return ProcessingBasis.objects.create(
        team=team,
        player=player,
        purpose=purpose,
        basis_type="synthetic-fe03-only",
        document_version="synthetic-fe03-only",
        approved_by=actor,
        evidence_reference="Synthetic fixture, not a production policy",
        valid_from=timezone.now() - timedelta(days=1),
    )


def child(team, actor, name):
    player = Player.objects.create(first_name=name, last_name="Synthetic", birth_date=date(2015, 6, 15))
    TeamPlayer.objects.create(team=team, player=player, added_by=actor, join_reason="Synthetic approved fixture")
    basis(team, actor, player)
    TeamEvent.objects.create(team=team, actor=actor, player=player, action="player_joined", reason="Synthetic fixture")
    return player


@pytest.mark.django_db
def test_fe03_team_filter_pagination_validation_role_and_private_roster():
    cache.clear()
    owner = coach("fe03-owner@example.test")
    outsider = coach("fe03-other@example.test")
    api = client(owner)
    alpha = api.post("/api/v1/teams", {"name": "Alpha", "birth_year": 2014}, format="json")
    beta = api.post("/api/v1/teams", {"name": "Beta", "birth_year": 2015}, format="json")
    assert alpha.status_code == beta.status_code == 201
    assert alpha.data["role"] == "primary" and alpha.data["player_count"] == 0
    assert api.post("/api/v1/teams", {"name": " "}, format="json").status_code == 400
    assert (
        api.post("/api/v1/teams", {"name": "Bad year", "birth_year": date.today().year + 1}, format="json").status_code
        == 400
    )
    assert (
        api.patch("/api/v1/teams/" + str(alpha.data["id"]), {"logo": "javascript:invalid"}, format="json").status_code
        == 400
    )
    for invalid in ["https://[broken", "https://example.test:invalid", "https://@example.test"]:
        assert api.patch("/api/v1/teams/" + str(alpha.data["id"]), {"logo": invalid}, format="json").status_code == 400
    first = Team.objects.get(pk=alpha.data["id"])
    second = Team.objects.get(pk=beta.data["id"])
    a = child(first, owner, "Alpha child")
    b = child(second, owner, "Beta child")
    assert [row["name"] for row in api.get("/api/v1/teams?q=Alpha").data["results"]] == ["Alpha"]
    for i in range(22):
        create_team(owner, {"name": f"Page {i:02}"})
    page = api.get("/api/v1/teams").data
    assert page["count"] == 24 and len(page["results"]) == 20 and page["next"]
    assert len(api.get("/api/v1/teams?page=2").data["results"]) == 4
    roster = api.get(f"/api/v1/teams/{first.pk}/players").data["results"]
    assert len(roster) == 1 and roster[0]["first_name"] == "Alpha child"
    assert str(b.pk) not in str(roster)
    assert api.get(f"/api/v1/teams/{second.pk}/players/{a.pk}").status_code == 404
    assert api.get(f"/api/v1/teams/{first.pk}/players/{a.pk}").status_code == 200
    assert client(outsider).get(f"/api/v1/teams/{first.pk}").status_code == 404
    assert client(outsider).get(f"/api/v1/teams/{first.pk}/players").status_code == 404
    assert api.patch(f"/api/v1/teams/{first.pk}", {"name": "Edited Alpha"}, format="json").status_code == 200
    assert api.get(f"/api/v1/teams/{first.pk}").data["name"] == "Edited Alpha"
    ProcessingBasis.objects.filter(player=a, purpose="profile").update(status="revoked", revoked_at=timezone.now())
    assert api.get(f"/api/v1/teams/{first.pk}/players").data["results"] == []
    assert api.get(f"/api/v1/teams/{first.pk}").data["player_count"] == 0
    assert str(a.pk) not in str(api.get(f"/api/v1/teams/{first.pk}/history").data)
    assert api.get(f"/api/v1/teams/{first.pk}/players/{a.pk}").status_code == 404


@pytest.mark.django_db
def test_fe03_primary_removes_assistant_with_separate_history_and_no_child_loss():
    owner, assistant, other = [coach(f"fe03-{key}@example.test") for key in ("owner", "assistant", "other")]
    team = create_team(owner, {"name": "Retained team"})
    player = child(team, owner, "Retained child")
    invitation = invite(team.pk, owner, assistant.email)
    resolve_invitation(invitation.pk, assistant, "accept")
    member = TeamCoach.objects.get(team=team, coach=assistant, status="active")
    url = f"/api/v1/teams/{team.pk}/coaches/{member.pk}/remove"
    assert client(assistant).post(url, {"reason": "No rights"}, format="json").status_code == 403
    assert client(other).post(url, {"reason": "No rights"}, format="json").status_code == 404
    assert client(owner).post(url, {"reason": ""}, format="json").status_code == 400
    assert client(owner).post(url, {"reason": "Synthetic membership termination"}, format="json").status_code == 204
    member.refresh_from_db()
    assert member.status == "ended" and member.left_at
    assert TeamEvent.objects.filter(team=team, coach=assistant, action="coach_joined").count() == 1
    assert TeamEvent.objects.filter(team=team, coach=assistant, action="coach_left").count() == 1
    assert Player.objects.filter(pk=player.pk).exists() and TeamPlayer.objects.filter(player=player).count() == 1
    assert client(assistant).get(f"/api/v1/teams/{team.pk}").status_code == 404


@pytest.mark.django_db
def test_fe03_real_dashboard_counts_purpose_guards_effective_assessments_and_status():
    owner = coach("fe03-dashboard@example.test")
    other = coach("fe03-other-dashboard@example.test")
    UserRole.objects.create(user=owner, role="parent")
    ParentProfile.objects.create(user=owner)
    team = create_team(owner, {"name": "Dashboard team"})
    create_team(owner, {"name": "Second team"})
    player = child(team, owner, "Measured child")
    parent = CustomUser.objects.create_user("fe03-parent@example.test", status="active")
    UserRole.objects.create(user=parent, role="parent")
    ParentProfile.objects.create(user=parent)
    PlayerAccessRequest.objects.create(parent=parent, target_coach=owner, expires_at=timezone.now() + timedelta(days=1))
    PlayerAccessRequest.objects.create(parent=owner, target_coach=other, expires_at=timezone.now() + timedelta(days=1))
    operator = CustomUser.objects.create_superuser(
        "fe03-operator@example.test", "Synthetic-Only-operator!", status="active"
    )
    version, protocol = methodology(operator, label="synthetic-fe03-only")
    assessment = Assessment.objects.create(
        player_id=player.pk,
        team_id=team.pk,
        author=owner,
        version=version,
        age_category=protocol.age_category,
        tested_on=date(2026, 6, 14),
        age_on_test=10,
        status="published",
        is_current=True,
        published_at=timezone.now(),
    )
    AssessmentMetric.objects.create(
        assessment=assessment,
        protocol=protocol,
        status="measured",
        raw_values={"successful": 16, "attempts": 20},
        result=Decimal(80),
        unit="%",
        conditions=protocol.conditions,
    )
    api = client(owner)
    url = f"/api/v1/teams/{team.pk}/dashboard"
    data = api.get(url).data
    assert (data["teams"], data["players"], data["pending_requests"]) == (2, 1, 1) and data["latest"] == []
    legal = basis(team, owner, player, "assessment")
    data = api.get(url).data
    assert len(data["latest"]) == 1 and data["latest"][0]["player_name"] == "Measured child Synthetic"
    assert data["latest"][0]["author"].startswith("Synthetic") and data["latest"][0]["version"] == version.label
    legal.status = "revoked"
    legal.revoked_at = timezone.now()
    legal.save()
    assert api.get(url).data["latest"] == []
    assert client(other).get(url).status_code == 404
    assert APIClient().get(url).status_code == 403
    Team.objects.filter(pk=team.pk).update(status="restricted")
    assert api.get(url).status_code == 403
