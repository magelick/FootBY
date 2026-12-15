"""Synthetic context adapter exercises the BE-04 boundary without granting real access."""

import copy
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal
from threading import Barrier

import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError as ModelValidationError
from django.db import close_old_connections, connection
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.test import APIClient

from assessments import services
from assessments.models import (
    AgeCategory,
    Assessment,
    AssessmentMethodology,
    Criterion,
    MethodologyVersion,
)
from assessments.models import TestProtocol as Protocol

TEAM = uuid.UUID("11111111-1111-1111-1111-111111111111")
PLAYER = uuid.UUID("22222222-2222-2222-2222-222222222222")


def synthetic_context(user, team_id, player_id, *, write):
    if str(team_id) != str(TEAM) or str(player_id) != str(PLAYER) or user.first_name == "revoked":
        raise PermissionDenied()
    can_write = user.first_name == "coach"
    if write and not can_write:
        raise PermissionDenied()
    return {"birth_date": date(2015, 6, 15), "can_write": can_write}


def methodology(admin, label="1", *, approved=True):
    method, _ = AssessmentMethodology.objects.get_or_create(name="Synthetic tests only")
    version = MethodologyVersion.objects.create(methodology=method, label=label)
    age = AgeCategory.objects.create(version=version, name="Synthetic U12", min_age=8, max_age=12)
    criterion = Criterion.objects.create(version=version, code="accuracy", name="Accuracy", category="Technique")
    protocol = Protocol.objects.create(
        version=version,
        criterion=criterion,
        age_category=age,
        formula="percent",
        unit="%",
        minimum=0,
        maximum=100,
        conditions="Synthetic 20 passes",
        frequency_days=30,
    )
    if approved:
        services.approve(version.pk, admin)
    return version, protocol


@pytest.fixture
def setup(db, settings):
    settings.FOOTBY_ASSESSMENT_CONTEXT = "tests.test_assessments.synthetic_context"
    user = get_user_model().objects.create_user("coach@example.test", first_name="coach", status="active")
    admin = get_user_model().objects.create_superuser("admin@example.test", "Synthetic-password-42")
    version, protocol = methodology(admin)
    data = {
        "team_id": TEAM,
        "version": version.id,
        "tested_on": date(2026, 6, 14),
        "metrics": [{"protocol": protocol.id, "status": "measured", "raw_values": {"successful": 16, "attempts": 20}}],
    }
    return user, admin, version, protocol, data


def test_determinism_validation_and_null(setup):
    user, _, _version, protocol, data = setup
    first = services.create(user, PLAYER, data)
    second = services.create(user, PLAYER, data)
    assert first.metrics.get().result == second.metrics.get().result == Decimal(80)
    assert first.age_on_test == 10
    assert first.metrics.get().unit == "%"
    for raw in (
        {"successful": 21, "attempts": 20},
        {"successful": -1, "attempts": 20},
        {"successful": 1, "attempts": 0},
        {"successful": "NaN", "attempts": 20},
        {"successful": True, "attempts": 20},
        {"successful": 1.5, "attempts": 20},
        {"value": 10},
    ):
        bad = copy.deepcopy(data)
        bad["metrics"][0]["raw_values"] = raw
        with pytest.raises(ValidationError):
            services.create(user, PLAYER, bad)
    assert Assessment.objects.count() == 2
    for metrics in ([], data["metrics"] * 2, [{"protocol": 99999, "status": "not_measured"}]):
        with pytest.raises(ValidationError):
            services.create(user, PLAYER, {**data, "metrics": metrics})
    missing = services.create(user, PLAYER, {**data, "metrics": [{"protocol": protocol.pk, "status": "not_measured"}]})
    zero = copy.deepcopy(data)
    zero["metrics"][0]["raw_values"]["successful"] = 0
    assert missing.metrics.get().result is None
    assert services.create(user, PLAYER, zero).metrics.get().result == 0
    draft, _ = methodology(setup[1], "unapproved", approved=False)
    with pytest.raises(ValidationError):
        services.create(user, PLAYER, {**data, "version": draft.pk})
    with pytest.raises(ValidationError):
        services.create(user, PLAYER, {**data, "tested_on": date(2010, 1, 1)})


def test_publication_correction_and_access(setup, settings):
    user, _, _, _, data = setup
    item = services.create(user, PLAYER, data)
    client = APIClient()
    client.force_authenticate(user)
    detail = f"/api/v1/assessments/{item.pk}"
    assert client.patch(detail, {"comment": "updated"}, format="json").status_code == 200
    assert client.post(detail + "/publish", {}, format="json").status_code == 200
    assert client.patch(detail, {"comment": "changed"}, format="json").status_code == 409
    assert client.post(detail + "/publish", {}, format="json").status_code == 409
    correction = services.correct(item.pk, user, {**data, "correction_reason": "Recording error"})
    services.publish(correction.pk, user)
    item.refresh_from_db()
    assert not item.is_current
    assert item.comment == "updated"
    assert item.metrics.get().result == 80
    assert Assessment.objects.filter(chain_id=item.chain_id, is_current=True).count() == 1
    with pytest.raises(services.Conflict):
        services.correct(item.pk, user, {**data, "correction_reason": "stale"})
    draft = services.create(user, PLAYER, data)
    parent = get_user_model().objects.create_user("parent@example.test", first_name="parent", status="active")
    client.force_authenticate(parent)
    assert client.get(f"/api/v1/assessments/{draft.pk}").status_code == 404
    assert client.get(detail).status_code == 200
    assert client.post(f"/api/v1/assessments/{draft.pk}/publish", {}, format="json").status_code == 403
    listing = f"/api/v1/players/{PLAYER}/assessments?team_id={TEAM}"
    result = client.get(listing)
    assert result.status_code == 200
    assert {row["status"] for row in result.data["results"]} == {"published"}
    assert client.get(listing + "&from=2026-07-01").data["count"] == 0
    assert client.get(listing.replace(str(TEAM), str(uuid.uuid4()))).status_code == 403
    parent.first_name = "revoked"
    parent.save()
    assert client.get(detail).status_code == 403
    del settings.FOOTBY_ASSESSMENT_CONTEXT
    client.force_authenticate(user)
    assert client.get(detail).status_code == 403


def test_versions_admin_and_progress(setup):
    user, admin, version, protocol, data = setup
    old = services.publish(services.create(user, PLAYER, data).pk, user)
    protocol.maximum = 90
    with pytest.raises(ModelValidationError):
        protocol.save()
    with pytest.raises(ModelValidationError):
        protocol.delete()
    version.label = "mutated"
    with pytest.raises(ModelValidationError):
        version.save()
    with pytest.raises(PermissionDenied):
        services.approve(version.pk, user)
    version2, protocol2 = methodology(admin, "2")
    new_data = {
        **data,
        "version": version2.pk,
        "metrics": [{"protocol": protocol2.pk, "status": "measured", "raw_values": {"successful": 10, "attempts": 20}}],
    }
    services.publish(services.create(user, PLAYER, new_data).pk, user)
    client = APIClient()
    client.force_authenticate(user)
    result = client.get(f"/api/v1/players/{PLAYER}/progress?team_id={TEAM}")
    assert result.status_code == 200
    assert {str(row["version"]) for row in result.data["results"]} == {str(version.pk), str(version2.pk)}
    assert old.metrics.get().result == 80
    assert (
        len(client.get(f"/api/v1/players/{PLAYER}/progress?team_id={TEAM}&version={version2.pk}").data["results"]) == 1
    )
    # Admin registration: published assessments and metrics cannot be edited by staff.
    from django.contrib import admin as django_admin

    from assessments.models import AssessmentMetric

    assert Assessment not in django_admin.site._registry
    assert AssessmentMetric not in django_admin.site._registry
    request = type("Request", (), {"user": admin})()
    model_admin = django_admin.site._registry[Protocol]
    assert "maximum" in model_admin.get_readonly_fields(request, protocol)
    assert not model_admin.has_delete_permission(request, protocol)


def test_api_rejects_spoofing_and_bad_inputs(setup):
    user, _, version, protocol, data = setup
    client = APIClient()
    url = f"/api/v1/players/{PLAYER}/assessments"
    assert client.get(url + f"?team_id={TEAM}").status_code == 403
    client.force_authenticate(user)
    payload = {**data, "team_id": str(TEAM), "version": str(version.pk), "tested_on": "2026-06-14"}
    for extra in ({"author": str(user.pk)}, {"status": "published"}, {"age_on_test": 18}):
        assert client.post(url, {**payload, **extra}, format="json").status_code == 400
    assert (
        client.post(
            url, {**payload, "metrics": [{"protocol": protocol.pk, "status": "garbage"}]}, format="json"
        ).status_code
        == 400
    )
    assert client.post(url, payload, format="json").status_code == 201
    assert client.get(url + f"?team_id={TEAM}&from=bad").status_code == 400
    assert client.get("/api/v1/schema/").status_code == 200


@pytest.mark.django_db(transaction=True)
def test_parallel_corrections(settings):
    if connection.vendor != "postgresql":
        pytest.skip("Real row locks require PostgreSQL; covered by KROK integration scenario")
    settings.FOOTBY_ASSESSMENT_CONTEXT = "tests.test_assessments.synthetic_context"
    user = get_user_model().objects.create_user("race@example.test", first_name="coach", status="active")
    admin = get_user_model().objects.create_superuser("race-admin@example.test", "Synthetic-password-42")
    version, protocol = methodology(admin)
    data = {
        "team_id": TEAM,
        "version": version.pk,
        "tested_on": date(2026, 6, 14),
        "metrics": [{"protocol": protocol.pk, "status": "measured", "raw_values": {"successful": 16, "attempts": 20}}],
    }
    original = services.publish(services.create(user, PLAYER, data).pk, user)
    candidates = [services.correct(original.pk, user, {**data, "correction_reason": "race"}) for _ in range(2)]
    barrier = Barrier(2)

    def worker(pk):
        close_old_connections()
        try:
            actor = get_user_model().objects.get(pk=user.pk)
            barrier.wait(timeout=10)
            try:
                services.publish(pk, actor)
                return "published"
            except services.Conflict:
                return "conflict"
        finally:
            close_old_connections()

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(worker, [item.pk for item in candidates]))
    assert sorted(results) == ["conflict", "published"]
    assert Assessment.objects.filter(chain_id=original.chain_id, is_current=True).count() == 1
    assert original.metrics.get().result == 80


def test_not_measured_rejects_non_object_raw(setup):
    user, _, version, protocol, data = setup
    client = APIClient()
    client.force_authenticate(user)
    payload = {**data, "team_id": str(TEAM), "version": str(version.pk), "tested_on": "2026-06-14"}
    for raw in (0, False, [], "", None):
        invalid = [{"protocol": protocol.pk, "status": "not_measured", "raw_values": raw}]
        response = client.post(f"/api/v1/players/{PLAYER}/assessments", {**payload, "metrics": invalid}, format="json")
        assert response.status_code == 400
    assert Assessment.objects.count() == 0


def test_observation_scale_and_identity_validation(setup):
    user, admin, _, _, data = setup
    version, protocol = methodology(admin, "scale", approved=False)
    protocol.formula = "observation"
    protocol.unit = "points"
    protocol.minimum, protocol.maximum = 1, 5
    for anchors in (["1", "2", "3", "4", "5"], [], False, "12345", {"1": "single anchor"}):
        protocol.anchors = anchors
        with pytest.raises(ModelValidationError):
            protocol.full_clean()
    protocol.anchors = {str(n): f"Observed description {n}" for n in range(1, 6)}
    protocol.save()
    services.approve(version.pk, admin)
    valid = {
        **data,
        "version": version.pk,
        "metrics": [{"protocol": protocol.pk, "status": "measured", "raw_values": {"value": 4}}],
    }
    assert services.create(user, PLAYER, valid).metrics.get().result == 4
    for value in (0, 6, 1.5):
        with pytest.raises(ValidationError):
            services.create(
                user,
                PLAYER,
                {**valid, "metrics": [{"protocol": protocol.pk, "status": "measured", "raw_values": {"value": value}}]},
            )
    version2, protocol2 = methodology(admin, "identity", approved=False)
    protocol2.formula, protocol2.unit = "identity", "seconds"
    protocol2.minimum, protocol2.maximum = 1, 60
    protocol2.save()
    services.approve(version2.pk, admin)
    measurement = services.create(
        user,
        PLAYER,
        {
            **data,
            "version": version2.pk,
            "metrics": [{"protocol": protocol2.pk, "status": "measured", "raw_values": {"value": "12.3456789"}}],
        },
    )
    assert measurement.metrics.get().result == Decimal("12.345679")
