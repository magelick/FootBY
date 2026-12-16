from datetime import timedelta

import pytest
from django.core.exceptions import ValidationError as ModelValidationError
from django.utils import timezone

from accounts.models import CoachProfile, ParentProfile, UserRole
from parent_access.models import AccessEvidence, CoachDirectory, ParentPlayer
from parent_access.services import grant_access
from privacy.models import Consent, DataSubjectRequest, InformationDocument, ProcessingBasis
from privacy.services import grant_basis
from teams.models import Team
from tests.test_contract import approve, post
from tests.test_fe03 import child

pytest_plugins = ["tests.test_contract"]


def policy(settings):
    settings.FOOTBY_PRIVACY_DOMAIN = "accounts.privacy_domain.AccountDomain"
    settings.FOOTBY_PRIVACY_POLICY = {
        "version": "synthetic-fe08-only",
        "request_days": 7,
        "purposes": ["profile", "photo", "assessment"],
        "documents": ["synthetic-fe08-v1"],
    }


def document(w, purpose="photo", **extra):
    return InformationDocument.objects.create(
        purpose=purpose,
        version="synthetic-fe08-v1",
        title=f"Synthetic {purpose} information only",
        body="Synthetic test-only operator text. Not a production legal document.",
        approved_by=w["admin"],
        approved_at=timezone.now(),
        review_at=timezone.now() + timedelta(days=1),
        acceptance_enabled=True,
        **extra,
    )


def accept(w, doc):
    return post(
        w["parent"],
        "/api/v1/me/consents",
        {"evidence_id": str(w["evidence"].pk), "document_id": str(doc.pk), "acknowledged": True},
        201,
    )


def consent_basis(w, receipt):
    consent = Consent.objects.get(pk=receipt["id"])
    return grant_basis(
        w["admin"],
        {
            "subject_id": consent.subject_id,
            "scope_id": consent.scope_id,
            "purpose": consent.purpose,
            "kind": "consent",
            "document_version": consent.document_version,
            "reference": "synthetic-operator-only",
            "consent": consent,
            "valid_until": consent.review_at,
            "review_at": consent.review_at,
        },
    )


def test_fe08_two_children_scope_and_profile_context(world, settings):
    w = world
    policy(settings)
    approve(w)
    team = Team.objects.get(pk=w["team"])
    second = child(team, w["coach_user"], "Synthetic second")
    third = child(team, w["coach_user"], "Synthetic foreign")
    e = AccessEvidence.objects.create(
        parent=w["parent_user"],
        team_id=team.pk,
        player_id=second.pk,
        verification="synthetic-proof-two",
        basis="synthetic-only",
        scope=["profile"],
        verified_by=w["admin"],
        expires_at=timezone.now() + timedelta(days=1),
    )
    grant_access(w["coach_user"], w["parent_user"], e)
    assert w["parent"].get("/api/v1/me/children").data["count"] == 2
    assert w["parent"].get(f"/api/v1/parent/players/{third.pk}?team_id={team.pk}").status_code == 403
    assert w["parent"].get(f"/api/v1/parent/players/{second.pk}?team_id={team.pk}").data["photo_id"] is None
    UserRole.objects.create(user=w["coach_user"], role="parent")
    ParentProfile.objects.create(user=w["coach_user"], contact="parent-only")
    CoachProfile.objects.filter(user=w["coach_user"]).update(contact="coach-only", education="coach-education")
    p = w["coach"].get("/api/v1/me/profile?role=parent").data
    assert p["contact"] == "parent-only" and p["education"] == "" and not p["has_photo"]
    token = w["coach"].get("/api/v1/auth/csrf").data["csrfToken"]

    def patch(role, data):
        return w["coach"].patch(f"/api/v1/me/profile?role={role}", data, format="json", HTTP_X_CSRFTOKEN=token)

    assert patch("parent", {"contact": "parent-updated"}).status_code == 200
    assert CoachProfile.objects.get(user=w["coach_user"]).contact == "coach-only"
    assert patch("parent", {"education": "forbidden"}).status_code == 403
    assert patch("coach", {"search_visible": False}).status_code == 200
    assert w["parent"].get("/api/v1/coach-search").data["count"] == 0
    CoachDirectory.objects.filter(coach=w["coach_user"]).update(listed=False)
    assert patch("coach", {"search_visible": True}).status_code == 200
    assert w["parent"].get("/api/v1/coach-search").data["count"] == 0


def test_fe08_real_document_consent_withdrawal_and_independent_basis(world, settings):
    w = world
    policy(settings)
    approve(w)
    doc = document(w)
    receipt = accept(w, doc)
    # Receipt alone cannot approve processing: operator has recorded no privacy basis.
    assert not ProcessingBasis.objects.exists()
    consent_basis(w, receipt)
    url = f"/api/v1/parent/media/{w['asset']}"
    assert w["parent"].get(url).status_code == 200
    post(w["parent"], f"/api/v1/consents/{receipt['id']}/revoke")
    assert w["parent"].get(url).status_code == 403  # no fallback to still-active legacy photo basis
    assert w["parent"].get(f"/api/v1/parent/players/{w['player']}?team_id={w['team']}").status_code == 200
    new = accept(w, doc)
    consent_basis(w, new)
    now = timezone.now()
    other = grant_basis(
        w["admin"],
        {
            "subject_id": w["player"],
            "scope_id": w["team"],
            "purpose": "photo",
            "kind": "other",
            "document_version": doc.version,
            "reference": "synthetic-independent-other",
            "valid_until": now + timedelta(days=1),
            "review_at": now + timedelta(days=1),
        },
    )
    post(w["parent"], f"/api/v1/consents/{new['id']}/revoke")
    assert w["parent"].get(url).status_code == 200
    other.refresh_from_db()
    assert not other.revoked_at
    assert ParentPlayer.objects.filter(revoked_at__isnull=True).count() == 1


def test_fe08_history_after_view_abandon_stop_request_and_account_cleanup(world, settings):
    w = world
    policy(settings)
    g = approve(w)
    doc = document(w)
    receipt = accept(w, doc)
    post(w["parent"], f"/api/v1/parent-access/{g.pk}/revoke", {"reason": "Synthetic viewing only"})
    assert Consent.objects.get(pk=receipt["id"]).status == "active"
    assert w["parent"].get("/api/v1/me/children").data["count"] == 0
    contexts = w["parent"].get("/api/v1/parent/privacy-contexts").data["results"]
    assert len(contexts) == 1 and "Child" not in contexts[0]["label"]
    context = w["parent"].get(f"/api/v1/parent/privacy-contexts/{w['evidence'].pk}").data
    assert context["consents"][0]["id"] == receipt["id"]
    assert w["parent"].get(f"/api/v1/privacy-documents/{doc.pk}").data["body"] == doc.body
    request = post(
        w["parent"],
        "/api/v1/me/data-subject-requests",
        {"subject_id": w["player"], "kind": "stop", "details": "Synthetic bounded request"},
        201,
    )
    assert request["kind"] == "stop" and request["details"] == "Synthetic bounded request"
    assert DataSubjectRequest.objects.get(pk=request["id"]).status == "pending"
    assert w["stranger"].get("/api/v1/me/data-subject-requests").data["count"] == 0
    assert w["parent"].get("/api/v1/me/deletion-request").data["impact"]["ready"]
    post(w["parent"], "/api/v1/me/deletion-request", {"confirmed": False}, 400)
    post(w["parent"], "/api/v1/me/deletion-request", {"confirmed": True}, 202)
    assert w["parent"].get("/api/v1/me").status_code == 403
    assert Consent.objects.filter(pk=receipt["id"]).exists()


def test_fe08_document_immutable_eligibility_and_idempotency(world, settings):
    w = world
    policy(settings)
    doc = document(w)
    receipt = accept(w, doc)
    again = post(
        w["parent"],
        "/api/v1/me/consents",
        {"evidence_id": str(w["evidence"].pk), "document_id": str(doc.pk), "acknowledged": True},
    )
    assert again["id"] == receipt["id"] and Consent.objects.count() == 1
    post(
        w["stranger"],
        "/api/v1/me/consents",
        {"evidence_id": str(w["evidence"].pk), "document_id": str(doc.pk), "acknowledged": True},
        403,
    )
    post(
        w["parent"],
        "/api/v1/me/consents",
        {"evidence_id": str(w["evidence"].pk), "document_id": str(doc.pk), "acknowledged": False},
        400,
    )
    doc.body = "Changed legal text"
    with pytest.raises(ModelValidationError):
        doc.save()
    doc.refresh_from_db()
    doc.acceptance_enabled = False
    doc.save(update_fields=["acceptance_enabled"])
    post(
        w["parent"],
        "/api/v1/me/consents",
        {"evidence_id": str(w["evidence"].pk), "document_id": str(doc.pk), "acknowledged": True},
        400,
    )
    assert w["parent"].get(f"/api/v1/privacy-documents/{doc.pk}").data["body"] == doc.body
    AccessEvidence.objects.filter(pk=w["evidence"].pk).update(revoked_at=timezone.now())
    assert w["parent"].get(f"/api/v1/parent/privacy-contexts/{w['evidence'].pk}").status_code == 403


def test_fe08_legacy_receipt_scoped_revoke_stops_only_dependent_legacy_basis(world, settings):
    from players.models import Consent as LegacyConsent
    from players.models import ProcessingBasis as LegacyBasis
    from players.models import RepresentativeVerification

    w = world
    policy(settings)
    approve(w)
    now = timezone.now()
    v = RepresentativeVerification.objects.create(
        representative=w["parent_user"],
        status="verified",
        verified_at=now,
        expires_at=now + timedelta(days=1),
        evidence_reference="synthetic-legacy-verification",
    )
    c = LegacyConsent.objects.create(
        purpose="photo",
        document_version="legacy-synthetic-v1",
        granted_by=w["parent_user"],
        verification=v,
        granted_at=now,
        evidence_reference="synthetic-legacy-consent",
    )
    LegacyBasis.objects.filter(player_id=w["player"], purpose="photo").update(status="revoked", revoked_at=now)
    b = LegacyBasis.objects.create(
        team_id=w["team"],
        player_id=w["player"],
        purpose="photo",
        basis_type="consent",
        document_version=c.document_version,
        approved_by=w["admin"],
        consent=c,
        evidence_reference="synthetic-legacy-approval",
        valid_from=now,
    )
    url = f"/api/v1/parent/privacy-contexts/{w['evidence'].pk}"
    receipt = w["parent"].get(url).data["consents"][0]
    assert (
        receipt["source"] == "players"
        and receipt["id"] == str(c.pk)
        and receipt["can_revoke"]
        and receipt["document_id"] is None
    )
    c.granted_at = now + timedelta(days=1)
    c.save(update_fields=["granted_at"])
    assert w["parent"].get(url).data["consents"][0]["effective_status"] == "not_effective"
    assert w["parent"].get(f"/api/v1/parent/media/{w['asset']}").status_code == 403
    c.granted_at = now
    c.save(update_fields=["granted_at"])
    assert w["parent"].get(f"/api/v1/parent/media/{w['asset']}").status_code == 200
    target = f"/api/v1/me/player-consents/{c.pk}/revoke"
    post(w["stranger"], target, {"evidence_id": str(w["evidence"].pk)}, 403)
    response = post(w["parent"], target, {"evidence_id": str(w["evidence"].pk)})
    assert response["effective_status"] == "revoked"
    b.refresh_from_db()
    assert b.revoked_at and b.status == "revoked"
    assert not ProcessingBasis.objects.exists()  # no invented canonical cutover
    assert w["parent"].get(f"/api/v1/parent/media/{w['asset']}").status_code == 403
    assert w["parent"].get(f"/api/v1/parent/players/{w['player']}?team_id={w['team']}").status_code == 200
    assert post(w["parent"], target, {"evidence_id": str(w["evidence"].pk)})["revoked_at"] == response["revoked_at"]
    # Ambiguous shared legacy receipts require the operator, never collateral changes.
    second = child(Team.objects.get(pk=w["team"]), w["coach_user"], "Legacy second")
    shared = LegacyConsent.objects.create(
        purpose="photo",
        document_version=c.document_version,
        granted_by=w["parent_user"],
        verification=v,
        granted_at=now,
        evidence_reference="synthetic-shared",
    )
    for player in [w["player"], second.pk]:
        LegacyBasis.objects.create(
            team_id=w["team"],
            player_id=player,
            purpose="photo",
            basis_type="consent",
            document_version=shared.document_version,
            approved_by=w["admin"],
            consent=shared,
            evidence_reference="synthetic-shared-basis",
            valid_from=now,
        )
    receipt = next(r for r in w["parent"].get(url).data["consents"] if r["id"] == str(shared.pk))
    assert not receipt["can_revoke"]
    post(w["parent"], f"/api/v1/me/player-consents/{shared.pk}/revoke", {"evidence_id": str(w["evidence"].pk)}, 400)
    shared.refresh_from_db()
    assert shared.status == "granted" and not shared.revoked_at


def test_fe08_current_representation_retains_history_and_requests_after_team_archival(world, settings):
    w = world
    policy(settings)
    approve(w)
    doc = document(w)
    receipt = accept(w, doc)
    post(w["coach"], f"/api/v1/teams/{w['team']}/archive", {"reason": "Synthetic archive"}, 204)
    contexts = w["parent"].get("/api/v1/parent/privacy-contexts").data
    assert contexts["count"] == 1 and "Child" not in contexts["results"][0]["label"]
    context = w["parent"].get(f"/api/v1/parent/privacy-contexts/{w['evidence'].pk}").data
    assert context["consents"][0]["id"] == receipt["id"] and not context["can_accept"] and context["documents"] == []
    assert w["parent"].get(f"/api/v1/privacy-documents/{doc.pk}").status_code == 200
    post(
        w["parent"],
        "/api/v1/me/consents",
        {"evidence_id": str(w["evidence"].pk), "document_id": str(doc.pk), "acknowledged": True},
        403,
    )
    post(w["parent"], "/api/v1/me/data-subject-requests", {"subject_id": w["player"], "kind": "stop"}, 201)
    assert w["parent"].get(f"/api/v1/parent/players/{w['player']}?team_id={w['team']}").status_code == 403


def test_fe08_missing_profile_uses_role_local_defaults_and_can_save(world, settings):
    w = world
    policy(settings)
    UserRole.objects.create(user=w["coach_user"], role="parent")
    ParentProfile.objects.create(user=w["coach_user"], contact="Parent contact remains private to parent context")
    CoachProfile.objects.filter(user=w["coach_user"]).delete()
    row = w["coach"].get("/api/v1/me/profile?role=coach").data
    assert row["contact"] == "" and row["education"] == "" and not row["has_photo"] and row["search_visible"]
    token = w["coach"].get("/api/v1/auth/csrf").data["csrfToken"]
    result = w["coach"].patch(
        "/api/v1/me/profile?role=coach",
        {"contact": "Coach context only", "education": "Coach education saved"},
        format="json",
        HTTP_X_CSRFTOKEN=token,
    )
    assert result.status_code == 200
    saved = CoachProfile.objects.get(user=w["coach_user"])
    assert saved.contact == "Coach context only" and saved.education == "Coach education saved"
    assert ParentProfile.objects.get(user=w["coach_user"]).contact == "Parent contact remains private to parent context"
    ParentProfile.objects.filter(user=w["coach_user"]).delete()
    assert w["coach"].get("/api/v1/me/profile?role=parent").data["contact"] == ""
    result = w["coach"].patch(
        "/api/v1/me/profile?role=parent", {"contact": "New parent contact"}, format="json", HTTP_X_CSRFTOKEN=token
    )
    assert result.status_code == 200 and ParentProfile.objects.get(user=w["coach_user"]).contact == "New parent contact"
    assert CoachProfile.objects.get(user=w["coach_user"]).contact == "Coach context only"


def test_fe08_operator_admin_validates_review_before_save_and_binds_approval_actor(world):
    from django.contrib import admin
    from django.test import RequestFactory

    w = world
    request = RequestFactory().post("/admin/privacy/informationdocument/add/")
    request.user = w["admin"]
    model_admin = admin.site._registry[InformationDocument]
    form_class = model_admin.get_form(request)
    values = {
        "purpose": "photo",
        "version": "synthetic-admin-only",
        "title": "Synthetic operator document",
        "body": "Synthetic test text, not production legal approval",
        "review_at_0": "2020-01-01",
        "review_at_1": "00:00:00",
        "acceptance_enabled": True,
        "approved_by": str(w["parent_user"].pk),
        "approved_at_0": "2000-01-01",
        "approved_at_1": "00:00:00",
    }
    invalid = form_class(data=values)
    assert not invalid.is_valid() and "review_at" in invalid.errors
    future = timezone.now() + timedelta(days=2)
    valid = form_class(data={**values, "review_at_0": future.date().isoformat(), "review_at_1": "12:00:00"})
    assert valid.is_valid(), valid.errors
    row = valid.save(commit=False)
    model_admin.save_model(request, row, valid, False)
    row.refresh_from_db()
    assert row.approved_by_id == w["admin"].pk and row.approved_at.date() == timezone.now().date()
    assert row.version == "synthetic-admin-only"


def test_fe08_missing_coach_profile_can_upload_own_photo_without_parent_contact(world, settings, tmp_path):
    from tests.test_players import image_upload

    w = world
    settings.PRIVATE_MEDIA_ROOT = tmp_path
    UserRole.objects.create(user=w["coach_user"], role="parent")
    ParentProfile.objects.create(user=w["coach_user"], contact="Parent context only")
    CoachProfile.objects.filter(user=w["coach_user"]).delete()
    token = w["coach"].get("/api/v1/auth/csrf").data["csrfToken"]
    result = w["coach"].post("/api/v1/me/photo", {"photo": image_upload()}, format="multipart", HTTP_X_CSRFTOKEN=token)
    assert result.status_code == 200 and result.data["has_photo"]
    assert CoachProfile.objects.get(user=w["coach_user"]).contact == ""
    assert ParentProfile.objects.get(user=w["coach_user"]).contact == "Parent context only"
    photo = w["coach"].get("/api/v1/me/photo")
    assert photo.status_code == 200 and b"".join(photo.streaming_content).startswith(b"\x89PNG")
