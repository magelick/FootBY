import copy
from datetime import timedelta

from django.utils import timezone

from accounts.models import ParentProfile, UserRole
from assessments.models import AgeCategory, Assessment, AssessmentMethodology, Criterion, MethodologyVersion
from assessments.models import TestProtocol as Protocol
from assessments.services import approve as approve_method
from teams.models import Player
from tests.test_contract import approve, post

pytest_plugins = ["tests.test_contract"]


def approved_method(admin, label="Synthetic FE06 1"):
    method, _ = AssessmentMethodology.objects.get_or_create(name="Synthetic FE06 only")
    version = MethodologyVersion.objects.create(methodology=method, label=label)
    age = AgeCategory.objects.create(version=version, name="Synthetic 8–18", min_age=8, max_age=18)
    protocols = []
    for code, category, formula, unit, low, high in [
        ("passing", "technical", "percent", "%", 0, 100),
        ("run", "physical", "identity", "s", 0, 60),
        ("decision", "tactical", "observation", "points", 1, 5),
        ("team", "teamwork", "observation", "points", 1, 5),
    ]:
        criterion = Criterion.objects.create(version=version, code=code, name=f"Synthetic {code}", category=category)
        protocols.append(
            Protocol.objects.create(
                version=version,
                criterion=criterion,
                age_category=age,
                formula=formula,
                unit=unit,
                minimum=low,
                maximum=high,
                conditions="Synthetic controlled test conditions",
                frequency_days=30,
                anchors={str(i): f"Synthetic anchor {i}" for i in range(1, 6)} if formula == "observation" else {},
            )
        )
    approve_method(version.pk, admin)
    return version, protocols


def input_data(team, version, protocols):
    raw = [{"successful": 16, "attempts": 20}, {"value": 12.5}, {"value": 3}, {}]
    return {
        "team_id": team,
        "version": str(version.pk),
        "tested_on": "2026-06-14",
        "comment": "Synthetic observation",
        "metrics": [
            {"protocol": p.pk, "status": "measured" if data else "not_measured", "raw_values": data}
            for p, data in zip(protocols, raw)
        ],
    }


def test_fe06_real_method_dynamic_validation_and_published_parent_boundary(world):
    w = world
    version, protocols = approved_method(w["admin"])
    data = input_data(w["team"], version, protocols)
    url = f"/api/v1/players/{w['player']}/assessments"
    before = Assessment.objects.count()
    for index, key, value in [(0, "successful", 21), (0, "attempts", 0), (2, "value", 6)]:
        invalid = copy.deepcopy(data)
        invalid["metrics"][index]["raw_values"][key] = value
        post(w["coach"], url, invalid, 400)
    assert Assessment.objects.count() == before
    draft = post(w["coach"], url, data, 201)
    assert float(draft["metrics"][0]["result"]) == 80 and draft["metrics"][3]["result"] is None
    assert draft["author_name"] == "Synthetic Adult" and draft["version_label"] == version.label
    approve(w)
    parent_url = f"/api/v1/parent/players/{w['player']}/assessments?team_id={w['team']}"
    assert w["parent"].get(parent_url).data["results"] == []
    assert w["parent"].get(f"/api/v1/parent/assessments/{draft['id']}").status_code == 404
    published = post(w["coach"], f"/api/v1/assessments/{draft['id']}/publish")
    assert published["status"] == "published"
    assert w["parent"].get(parent_url).data["count"] == 1
    assert float(w["parent"].get(f"/api/v1/parent/assessments/{draft['id']}").data["metrics"][0]["result"]) == 80
    post(w["parent"], f"/api/v1/assessments/{draft['id']}/publish", expected=403)
    token = w["parent"].get("/api/v1/auth/csrf").data["csrfToken"]
    assert (
        w["parent"]
        .patch(f"/api/v1/parent/assessments/{draft['id']}", {}, format="json", HTTP_X_CSRFTOKEN=token)
        .status_code
        == 405
    )
    methods = w["coach"].get("/api/v1/methodologies").data["results"]
    assert next(m for m in methods if str(m["id"]) == str(version.pk))["methodology_name"] == "Synthetic FE06 only"


def test_fe06_real_correction_retains_original_and_progress_counts_only_current(world):
    w = world
    version, protocols = approved_method(w["admin"])
    data = input_data(w["team"], version, protocols)
    original = post(w["coach"], f"/api/v1/players/{w['player']}/assessments", data, 201)
    post(w["coach"], f"/api/v1/assessments/{original['id']}/publish")
    fixed = copy.deepcopy(data)
    fixed["metrics"][0]["raw_values"]["successful"] = 18
    fixed["correction_reason"] = "Synthetic documented correction"
    correction = post(w["coach"], f"/api/v1/assessments/{original['id']}/correct", fixed, 201)
    assert correction["id"] != original["id"] and str(correction["supersedes"]) == original["id"]
    assert Assessment.objects.get(pk=original["id"]).is_current
    post(w["coach"], f"/api/v1/assessments/{correction['id']}/publish")
    progress = w["coach"].get(f"/api/v1/players/{w['player']}/progress?team_id={w['team']}").data
    assert progress["count"] == 1 and progress["results"][0]["id"] == correction["id"]
    assert float(progress["results"][0]["metrics"][0]["result"]) == 90
    old = w["coach"].get(f"/api/v1/assessments/{original['id']}").data
    assert float(old["metrics"][0]["result"]) == 80 and old["is_current"] is False
    post(w["coach"], f"/api/v1/assessments/{original['id']}/correct", fixed, 409)
    history = w["coach"].get(f"/api/v1/players/{w['player']}/assessments?team_id={w['team']}").data
    assert history["count"] == 3  # also includes the existing BE07 draft fixture
    assert (
        w["coach"].get(f"/api/v1/players/{w['player']}/progress?team_id={w['team']}&from=2026-06-15").data["count"] == 0
    )


def test_fe06_parent_route_requires_actual_grant_for_combined_role_and_revocation(world):
    w = world
    version, protocols = approved_method(w["admin"])
    data = input_data(w["team"], version, protocols)
    item = post(w["coach"], f"/api/v1/players/{w['player']}/assessments", data, 201)
    post(w["coach"], f"/api/v1/assessments/{item['id']}/publish")
    UserRole.objects.create(user=w["coach_user"], role="parent")
    ParentProfile.objects.create(user=w["coach_user"])
    url = f"/api/v1/parent/players/{w['player']}/assessments?team_id={w['team']}"
    assert w["coach"].get(url).status_code == 403  # coach membership is not a parent grant
    grant = approve(w)
    assert w["parent"].get(url).data["count"] == 1
    post(w["coach"], f"/api/v1/parent-access/{grant.pk}/revoke", {"reason": "Synthetic review"})
    assert w["parent"].get(url).status_code == 403
    assert w["parent"].get(f"/api/v1/parent/assessments/{item['id']}").status_code == 403
    Player.objects.filter(pk=w["player"]).update(birth_date=None)
    post(w["coach"], f"/api/v1/players/{w['player']}/assessments", data, 400)
    future = copy.deepcopy(data)
    future["tested_on"] = (timezone.localdate() + timedelta(days=1)).isoformat()
    post(w["coach"], f"/api/v1/players/{w['player']}/assessments", future, 400)
