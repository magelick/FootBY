from datetime import timedelta

from django.utils import timezone

from accounts.models import ParentProfile, UserRole
from parent_access.models import AccessEvidence, ParentPlayer, PlayerAccessRequest, PlayerInvitation
from tests.test_contract import post

pytest_plugins = ["tests.test_contract"]


def test_fe07_evidence_approval_search_retry_and_primary_boundary(world):
    w = world
    url = "/api/v1/access-requests"
    assert w["parent"].get("/api/v1/coach-search?q=Synthetic").data["count"] == 1
    assert w["parent"].get("/api/v1/coach-search?q=Child").data["count"] == 0
    assert w["parent"].get("/api/v1/access-evidence").status_code == 403
    item = post(w["parent"], url, {"target_coach": str(w["coach_user"].pk), "message": "Synthetic contact"}, 201)
    post(w["parent"], url, {"target_coach": str(w["coach_user"].pk)}, 409)
    choices_url = f"/api/v1/access-evidence?request_id={item['id']}"
    choices = w["coach"].get(choices_url).data["results"]
    assert len(choices) == 1 and str(choices[0]["id"]) == str(w["evidence"].pk)
    assert "verification" not in choices[0] and choices[0]["child_name"] == "Synthetic Child"
    assert w["assistant"].get(choices_url).status_code == 404
    post(w["coach"], f"{url}/{item['id']}/approve", {}, 400)
    AccessEvidence.objects.filter(pk=w["evidence"].pk).update(revoked_at=timezone.now())
    assert w["coach"].get(choices_url).data["count"] == 0
    post(w["coach"], f"{url}/{item['id']}/approve", {"evidence_id": str(w["evidence"].pk)}, 403)
    assert not ParentPlayer.objects.exists()
    post(w["coach"], f"{url}/{item['id']}/reject", {"reason": "contact_operator"})
    rejected = w["parent"].get(f"{url}/{item['id']}").data
    assert rejected["decision_reason"] == "contact_operator" and rejected["retry_at"]
    post(w["parent"], url, {"target_coach": str(w["coach_user"].pk)}, 429)


def test_fe07_invitation_lifecycle_current_authority_and_safe_history(world):
    w = world
    url = "/api/v1/player-invitations"
    item = post(w["coach"], url, {"evidence_id": str(w["evidence"].pk)}, 201)
    assert set(item) == {"id", "token"}
    detail = w["coach"].get(f"{url}/{item['id']}").data
    assert detail["status"] == "pending" and "digest" not in detail and "token" not in detail
    assert w["parent"].get(f"{url}/{item['id']}").status_code == 200
    assert w["stranger"].get(f"{url}/{item['id']}").status_code == 404
    post(w["stranger"], f"{url}/accept", {"token": item["token"]}, 400)
    post(w["parent"], f"{url}/{item['id']}/cancel", {}, 403)
    post(w["coach"], f"{url}/{item['id']}/cancel")
    post(w["parent"], f"{url}/accept", {"token": item["token"]}, 409)
    expired = post(w["coach"], url, {"evidence_id": str(w["evidence"].pk)}, 201)
    PlayerInvitation.objects.filter(pk=expired["id"]).update(expires_at=timezone.now() - timedelta(seconds=1))
    assert w["coach"].get(f"{url}/{expired['id']}").data["status"] == "expired"
    post(w["parent"], f"{url}/accept", {"token": expired["token"]}, 400)
    live = post(w["coach"], url, {"evidence_id": str(w["evidence"].pk)}, 201)
    grant = post(w["parent"], f"{url}/accept", {"token": live["token"]})
    post(w["parent"], f"{url}/accept", {"token": live["token"]}, 409)
    assert ParentPlayer.objects.count() == 1
    post(w["coach"], f"/api/v1/parent-access/{grant['id']}/revoke", {"reason": "Synthetic review"})
    history = w["parent"].get("/api/v1/me/parent-grants").data["results"]
    assert len(history) == 1 and history[0]["status"] == "revoked" and history[0]["effective_scope"] == []
    assert history[0]["reason"] == "Synthetic review" and "Child" not in history[0]["child_name"]


def test_fe07_parent_card_media_always_require_grant_even_hybrid_and_revoke(world):
    w = world
    UserRole.objects.create(user=w["coach_user"], role="parent")
    ParentProfile.objects.create(user=w["coach_user"])
    url = f"/api/v1/parent/players/{w['player']}?team_id={w['team']}"
    media = f"/api/v1/parent/media/{w['asset']}"
    assert w["coach"].get(url).status_code == 403 and w["coach"].get(media).status_code == 403
    request = post(w["parent"], "/api/v1/access-requests", {"target_coach": str(w["coach_user"].pk)}, 201)
    approved = post(
        w["coach"], f"/api/v1/access-requests/{request['id']}/approve", {"evidence_id": str(w["evidence"].pk)}
    )
    assert str(approved["player_id"]) == w["player"]
    card = w["parent"].get(url)
    assert card.status_code == 200 and card.data["photo_id"] == w["asset"]
    assert w["parent"].get(media).status_code == 200
    assert w["stranger"].get(url).status_code == 403 and w["stranger"].get(media).status_code == 403
    g = ParentPlayer.objects.get()
    post(w["parent"], f"/api/v1/parent-access/{g.pk}/revoke", {"reason": "Synthetic access only"})
    assert w["parent"].get(url).status_code == 403 and w["parent"].get(media).status_code == 403
    assert w["parent"].get("/api/v1/access-notifications").data["count"] == 0
    assert w["parent"].get("/api/v1/me/children").data["count"] == 0
    assert w["parent"].get(f"/api/v1/access-requests/{request['id']}").data["status"] == "approved"
    assert PlayerAccessRequest.objects.count() == 1


def test_fe07_accept_returns_current_scope_for_assessment_only_landing(world):
    w = world
    e = AccessEvidence.objects.create(
        parent=w["parent_user"],
        team_id=w["team"],
        player_id=w["player"],
        verification="synthetic-partial-proof",
        basis="synthetic-only",
        scope=["assessments"],
        verified_by=w["admin"],
        expires_at=timezone.now() + timedelta(days=1),
    )
    invitation = post(w["coach"], "/api/v1/player-invitations", {"evidence_id": str(e.pk)}, 201)
    grant = post(w["parent"], "/api/v1/player-invitations/accept", {"token": invitation["token"]})
    assert grant["effective_scope"] == ["assessments"] and "Child" not in grant["child_name"]
    assert w["parent"].get(f"/api/v1/parent/players/{w['player']}?team_id={w['team']}").status_code == 403
    assert w["parent"].get(f"/api/v1/parent/media/{w['asset']}").status_code == 403
    post(w["coach"], f"/api/v1/assessments/{w['assessment']['id']}/publish")
    assert w["parent"].get(f"/api/v1/parent/players/{w['player']}/progress?team_id={w['team']}").data["count"] == 1
