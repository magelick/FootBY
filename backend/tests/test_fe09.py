import json
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from io import StringIO
from threading import Event

import pytest
from django.core.management import call_command
from django.db import close_old_connections, connection, transaction
from django.utils import timezone

from accounts.models import CustomUser, ParentProfile, UserRole
from parent_access.models import ParentPlayer, PlayerAccessRequest, PlayerInvitation
from privacy import services
from privacy.events import emit
from privacy.models import Notification
from teams.models import CoachInvitation, OwnershipTransfer
from tests.test_contract import approve, post

pytest_plugins = ["tests.test_contract"]


def notices(w, kind):
    return Notification.objects.filter(recipient=w["parent_user"], type=kind)


def test_fe09_real_approval_publication_single_event_and_reads(world):
    w = world
    grant = approve(w)
    assert notices(w, "access_request_approved").count() == 1
    request = PlayerAccessRequest.objects.get(parent=w["parent_user"])
    emit("access_request_approved", w["coach_user"], request, [w["parent_user"]])
    assert notices(w, "access_request_approved").count() == 1
    post(w["coach"], f"/api/v1/assessments/{w['assessment']['id']}/publish")
    post(w["coach"], f"/api/v1/assessments/{w['assessment']['id']}/publish", {}, 409)
    assert notices(w, "assessment_published").count() == 1
    unread = "/api/v1/notifications/unread?role=parent"
    assert w["parent"].get(unread).data["unread_count"] == 2
    item = notices(w, "access_request_approved").get()
    read = post(w["parent"], f"/api/v1/notifications/{item.pk}/read?role=parent")
    assert (
        read["read_at"]
        and post(w["parent"], f"/api/v1/notifications/{item.pk}/read?role=parent")["read_at"] == read["read_at"]
    )
    assert w["parent"].get(unread).data["unread_count"] == 1
    for i in range(25):
        services.notify(w["parent_user"], __import__("uuid").uuid4(), "access_lifecycle", grant.pk)
    assert w["parent"].get(unread).data["unread_count"] == 26
    page = w["parent"].get("/api/v1/notifications?role=parent").data
    assert page["count"] == 27 and page["next"]
    all_read = post(w["parent"], "/api/v1/notifications/read-all?role=parent")
    assert all_read["updated"] == 26 and all_read["unread_count"] == 0
    assert w["parent"].get(unread).data["unread_count"] == 0
    assert post(w["parent"], "/api/v1/notifications/read-all?role=parent")["updated"] == 0


def test_fe09_lifecycle_expiry_cancel_transfer_and_generic_revocation(world):
    w = world
    created = post(w["parent"], "/api/v1/access-requests", {"target_coach": str(w["coach_user"].pk)}, 201)
    assert (
        Notification.objects.filter(
            recipient=w["coach_user"], type="access_request_created", resource_id=created["id"]
        ).count()
        == 1
    )
    PlayerAccessRequest.objects.filter(pk=created["id"]).update(expires_at=timezone.now() - timedelta(seconds=1))
    assert w["parent"].get("/api/v1/access-requests").data["results"][0]["status"] == "expired"
    assert notices(w, "access_request_expired").count() == 1
    w["parent"].get("/api/v1/access-requests")
    assert notices(w, "access_request_expired").count() == 1
    invitation = post(w["coach"], "/api/v1/player-invitations", {"evidence_id": str(w["evidence"].pk)}, 201)
    assert notices(w, "player_invitation_created").count() == 1
    post(w["coach"], f"/api/v1/player-invitations/{invitation['id']}/cancel")
    assert notices(w, "player_invitation_cancelled").count() == 1
    stale = post(w["coach"], "/api/v1/player-invitations", {"evidence_id": str(w["evidence"].pk)}, 201)
    PlayerInvitation.objects.filter(pk=stale["id"]).update(expires_at=timezone.now() - timedelta(seconds=1))
    transfer = post(
        w["coach"],
        f"/api/v1/teams/{w['team']}/transfer-ownership",
        {"recipient_id": str(w["assistant_user"].pk), "reason": "Synthetic transfer"},
        201,
    )
    assert (
        Notification.objects.filter(
            recipient=w["assistant_user"], type="ownership_transfer_created", resource_id=transfer["id"]
        ).count()
        == 1
    )
    post(w["coach"], f"/api/v1/ownership-transfers/{transfer['id']}/cancel")
    assert (
        Notification.objects.filter(
            recipient=w["assistant_user"], type="ownership_transfer_cancelled", resource_id=transfer["id"]
        ).count()
        == 1
    )
    # Expiry worker mutates only due pending rows, then retry is idempotent.
    output = StringIO()
    call_command("process_notifications", stdout=output)
    assert notices(w, "player_invitation_expired").count() == 1
    call_command("process_notifications", stdout=StringIO())
    assert notices(w, "player_invitation_expired").count() == 1
    assert PlayerInvitation.objects.get(pk=stale["id"]).status == "expired"
    assert not OwnershipTransfer.objects.filter(pk=transfer["id"], status="pending").exists()
    assert CoachInvitation.objects.filter(team_id=w["team"], status="accepted").exists()


def test_fe09_current_role_scope_open_no_pii_after_revoke(world):
    w = world
    grant = approve(w)
    UserRole.objects.create(user=w["coach_user"], role="parent")
    ParentProfile.objects.create(user=w["coach_user"])
    post(w["assistant"], f"/api/v1/assessments/{w['assessment']['id']}/publish")
    item = notices(w, "assessment_published").get()
    target = w["parent"].get(f"/api/v1/notifications/{item.pk}/open?role=parent")
    assert target.status_code == 200 and "/parent/children/" in target.data["target"]
    coach_item = Notification.objects.get(recipient=w["coach_user"], type="assessment_published")
    assert w["coach"].get(f"/api/v1/notifications/{coach_item.pk}/open?role=coach").status_code == 200
    assert w["coach"].get(f"/api/v1/notifications/{coach_item.pk}/open?role=parent").status_code == 404
    assert w["coach"].get("/api/v1/notifications?role=parent").data["count"] == 0
    assert w["stranger"].get(f"/api/v1/notifications/{item.pk}/open?role=parent").status_code == 404
    post(w["coach"], f"/api/v1/parent-access/{grant.pk}/revoke", {"reason": "Synthetic authority ended"})
    post(w["coach"], f"/api/v1/parent-access/{grant.pk}/revoke", {"reason": "Synthetic duplicate"})
    assert notices(w, "access_revoked").count() == 1
    stale = w["parent"].get(f"/api/v1/notifications/{item.pk}/open?role=parent")
    assert stale.status_code == 404 and "Synthetic Child" not in str(stale.data)
    assert w["parent"].get(f"/api/v1/parent/players/{w['player']}?team_id={w['team']}").status_code == 403
    assert w["parent"].get(f"/api/v1/parent/media/{w['asset']}").status_code == 403
    rows = w["parent"].get("/api/v1/notifications?role=parent").data["results"]
    assert all(r["id"] != str(item.pk) for r in rows)
    revoked = notices(w, "access_revoked").get()
    assert w["parent"].get(f"/api/v1/notifications/{revoked.pk}/open?role=parent").data["target"] == "/parent/access"
    assert all(
        "Synthetic Child" not in json.dumps(r["safe_payload"])
        and "photo" not in json.dumps(r["safe_payload"])
        and "token" not in json.dumps(r["safe_payload"])
        for r in rows
    )


@pytest.mark.django_db(transaction=True)
def test_fe09_notification_rollback_retry_concurrent_delivery(world, mailoutbox, monkeypatch):
    w = world
    # Pending request is the safe own lifecycle resource, independent of child grant.
    request = PlayerAccessRequest.objects.create(
        parent=w["parent_user"], target_coach=w["coach_user"], expires_at=timezone.now() + timedelta(days=1)
    )
    before = Notification.objects.count()
    mail_before = len(mailoutbox)
    with pytest.raises(RuntimeError), transaction.atomic():
        emit("access_request_approved", w["coach_user"], request, [w["parent_user"]])
        raise RuntimeError("Synthetic rollback")
    assert Notification.objects.count() == before and len(mailoutbox) == mail_before
    original = services.send_mail

    def broken(*args, **kwargs):
        raise OSError("Synthetic SMTP failure")

    monkeypatch.setattr(services, "send_mail", broken)
    row = emit("access_request_approved", w["coach_user"], request, [w["parent_user"]])[0]
    row.refresh_from_db()
    assert not row.email_delivered_at and row.email_requested
    monkeypatch.setattr(services, "send_mail", original)
    call_command("process_notifications", stdout=StringIO())
    row.refresh_from_db()
    assert row.email_delivered_at
    services.deliver(row.pk)
    letters = [m for m in mailoutbox[mail_before:] if w["parent_user"].email in m.to]
    assert len(letters) == 1 and "Synthetic Child" not in letters[0].body and "token=" not in letters[0].body
    if connection.vendor != "postgresql":
        return  # full PG evaluate exercises the real contention below
    key = __import__("uuid").uuid4()

    def send(_):
        close_old_connections()
        try:
            u = CustomUser.objects.get(pk=w["parent_user"].pk)
            item = services.notify(
                u, key, "playeraccessrequest", request.pk, email=True, kind="access_request_approved"
            )
            services.deliver(item.pk)
            return item.pk
        finally:
            close_old_connections()

    before_mail = len([m for m in mailoutbox if w["parent_user"].email in m.to])
    with ThreadPoolExecutor(max_workers=2) as pool:
        ids = list(pool.map(send, range(2)))
    assert ids[0] == ids[1] and Notification.objects.filter(recipient=w["parent_user"], event_key=key).count() == 1
    assert len([m for m in mailoutbox if w["parent_user"].email in m.to]) == before_mail + 1


@pytest.mark.django_db(transaction=True)
def test_fe09_account_cleanup_does_not_wait_for_busy_parent_notification_recipient(world, settings):
    if connection.vendor != "postgresql":
        pytest.skip("Actual PostgreSQL NOWAIT recipient/parent contention")
    w = world
    approve(w)
    settings.FOOTBY_PRIVACY_DOMAIN = "accounts.privacy_domain.AccountDomain"
    settings.FOOTBY_PRIVACY_POLICY = {"version": "synthetic-only", "request_days": 7}
    locked = Event()
    release = Event()

    def parent_transition():
        close_old_connections()
        try:
            with transaction.atomic():
                CustomUser.objects.select_for_update().get(pk=w["parent_user"].pk)
                locked.set()
                assert release.wait(10)
        finally:
            close_old_connections()

    with ThreadPoolExecutor(max_workers=1) as pool:
        holder = pool.submit(parent_transition)
        assert locked.wait(5)
        try:
            post(w["coach"], "/api/v1/me/deletion-request", {"confirmed": True}, 409)
            w["coach_user"].refresh_from_db()
            assert w["coach_user"].is_active
            assert not notices(w, "access_revoked").exists()
        finally:
            release.set()
            holder.result(timeout=10)
    post(w["coach"], "/api/v1/me/deletion-request", {"confirmed": True}, 202)
    assert ParentPlayer.objects.get(parent=w["parent_user"]).revoked_at
    assert notices(w, "access_revoked").count() == 1
