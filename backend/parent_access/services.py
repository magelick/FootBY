import hashlib
import secrets
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import NotFound, PermissionDenied, Throttled, ValidationError

from accounts.models import CustomUser, UserRole
from accounts.views import Conflict
from privacy.events import emit, expire_access_requests

from . import policy
from .models import (
    AccessAudit,
    AccessEvidence,
    AccessNotification,
    CoachDirectory,
    ParentPlayer,
    PlayerAccessRequest,
    PlayerInvitation,
)


def account(user, role):
    if (
        not user.is_active
        or user.status != "active"
        or not user.email_verified_at
        or not UserRole.objects.filter(user=user, role=role).exists()
    ):
        raise PermissionDenied("Требуется подтверждённый аккаунт с назначенной ролью")


def lock_parent(parent):
    # Serializes requests, grants, revocations and notification issuance per parent,
    # including different request/invitation rows for the same pair.
    return CustomUser.objects.select_for_update().get(pk=parent.pk)


def evidence_for(pk, parent=None):
    e = AccessEvidence.objects.select_for_update().filter(pk=pk).first()
    if e is None:
        raise NotFound()
    if (parent and e.parent_id != parent.pk) or e.revoked_at or e.expires_at <= timezone.now():
        raise PermissionDenied("Подтверждение недействительно")
    if not e.verification.strip() or not e.basis.strip() or not e.verified_by.is_staff or not e.verified_by.is_active:
        raise PermissionDenied("Представитель и основание не проверены оператором")
    if not e.scope or not isinstance(e.scope, list) or set(e.scope) - {"profile", "assessments", "media"}:
        raise PermissionDenied("Недопустимый scope")
    account(e.parent, "parent")
    return e


def audit(actor, action, resource, reason=""):
    AccessAudit.objects.create(actor=actor, action=action, resource_id=resource.pk, reason=reason)


def visible_coaches():
    return (
        CoachDirectory.objects.filter(
            listed=True,
            approved_by__is_staff=True,
            approved_by__is_active=True,
            coach__is_active=True,
            coach__status="active",
            coach__email_verified_at__isnull=False,
            coach__roles__role="coach",
        )
        .filter(Q(coach__coachprofile__search_visible=True) | Q(coach__coachprofile__isnull=True))
        .select_related("coach")
        .order_by("coach_id")
    )


@transaction.atomic
def create_request(parent, coach, *, team_id=None, player_id=None, message=""):
    parent = lock_parent(parent)
    account(parent, "parent")
    if not visible_coaches().filter(coach=coach).exists():
        raise NotFound()
    if player_id and not team_id:
        raise ValidationError("Для игрока нужна команда")
    if team_id:
        # Never disclose whether an arbitrary child ID exists.
        policy.check(coach, team_id, player_id, action="request")
    now = timezone.now()
    previous = PlayerAccessRequest.objects.filter(parent=parent, target_coach=coach)
    expire_access_requests(previous)
    if previous.filter(status="pending").exists():
        raise Conflict("Запрос уже ожидает решения")
    if previous.filter(
        status="rejected", resolved_at__gt=now - timedelta(hours=getattr(settings, "FOOTBY_ACCESS_RETRY_HOURS", 48))
    ).exists():
        raise Throttled(detail="Повтор после отказа пока недоступен")
    if PlayerAccessRequest.objects.filter(parent=parent, created_at__gt=now - timedelta(hours=1)).count() >= getattr(
        settings, "FOOTBY_ACCESS_REQUESTS_PER_HOUR", 5
    ):
        raise Throttled()
    r = PlayerAccessRequest.objects.create(
        parent=parent,
        target_coach=coach,
        team_id=team_id,
        player_id=player_id,
        message=message,
        expires_at=now + timedelta(days=getattr(settings, "FOOTBY_ACCESS_REQUEST_DAYS", 7)),
    )
    audit(parent, "request", r)
    emit("access_request_created", parent, r, [coach])
    return r


def grant_access(actor, parent, e):
    policy.check(actor, e.team_id, e.player_id, action="manage", basis=e.basis)
    grant, created = ParentPlayer.objects.get_or_create(
        parent=parent,
        team_id=e.team_id,
        player_id=e.player_id,
        revoked_at__isnull=True,
        defaults={
            "evidence": e,
            "scope": e.scope,
            "verification": e.verification,
            "basis": e.basis,
            "granted_at": timezone.now(),
            "granted_by": actor,
        },
    )
    if created:
        AccessNotification.objects.create(recipient=parent, grant=grant, event_key=f"grant:{grant.pk}")
        audit(actor, "grant", grant)
    return grant


@transaction.atomic
def resolve_request(actor, pk, action, evidence_id=None, reason=""):
    original = PlayerAccessRequest.objects.get(pk=pk)
    parent = lock_parent(original.parent)
    r = PlayerAccessRequest.objects.select_for_update().get(pk=pk)
    if action == "cancel":
        if actor.pk != parent.pk:
            raise PermissionDenied()
    else:
        account(actor, "coach")
        if actor.pk != r.target_coach_id:
            raise PermissionDenied()
    if r.status != "pending":
        raise Conflict("Запрос уже завершён")
    now = timezone.now()
    if r.expires_at <= now:
        r.status = "expired"
    elif action == "approve":
        if not evidence_id:
            raise ValidationError("Нужно подтверждение оператора")
        e = evidence_for(evidence_id, parent)
        if (r.team_id and r.team_id != e.team_id) or (r.player_id and r.player_id != e.player_id):
            raise PermissionDenied()
        grant_access(actor, parent, e)
        r.team_id, r.player_id = e.team_id, e.player_id
        r.status = "approved"
    else:
        if action not in {"reject", "cancel"}:
            raise ValidationError("Недопустимое действие")
        r.status = "rejected" if action == "reject" else "cancelled"
    r.decision_reason = reason if action == "reject" else ""
    r.resolved_at, r.resolved_by = now, actor
    r.save()
    audit(actor, r.status, r)
    recipients = (
        [r.parent, r.target_coach]
        if r.status == "expired"
        else [r.target_coach]
        if r.status == "cancelled"
        else [r.parent]
    )
    emit(f"access_request_{r.status}", actor, r, recipients)
    return r


@transaction.atomic
def invite(actor, evidence_id):
    account(actor, "coach")
    initial = AccessEvidence.objects.get(pk=evidence_id)
    parent = lock_parent(initial.parent)
    e = evidence_for(evidence_id, parent)
    policy.check(actor, e.team_id, e.player_id, action="manage", basis=e.basis)
    if PlayerInvitation.objects.filter(
        parent=parent, created_at__gt=timezone.now() - timedelta(hours=1)
    ).count() >= getattr(settings, "FOOTBY_ACCESS_INVITATIONS_PER_HOUR", 5):
        raise Throttled()
    raw = secrets.token_urlsafe(32)
    invitation = PlayerInvitation.objects.create(
        parent=parent,
        target_email=parent.email,
        evidence=e,
        invited_by=actor,
        digest=hashlib.sha256(raw.encode()).hexdigest(),
        expires_at=timezone.now() + timedelta(hours=getattr(settings, "FOOTBY_ACCESS_INVITATION_HOURS", 24)),
    )
    audit(actor, "invite", invitation)
    emit("player_invitation_created", actor, invitation, [parent])
    # Only the secret token is returned; the frontend builds a child-data-free URL.
    return invitation, raw


@transaction.atomic
def accept(actor, raw):
    account(actor, "parent")
    actor = lock_parent(actor)
    i = PlayerInvitation.objects.select_for_update().filter(digest=hashlib.sha256(raw.encode()).hexdigest()).first()
    if not i or i.parent_id != actor.pk or i.target_email != actor.email:
        raise ValidationError("Приглашение недействительно")
    if i.status != "pending":
        raise Conflict("Приглашение использовано")
    if i.expires_at <= timezone.now():
        i.status, i.resolved_at = "expired", timezone.now()
        i.save()
        emit("player_invitation_expired", actor, i, [i.parent, i.invited_by])
        return None
    e = evidence_for(i.evidence_id, actor)
    # Revalidate issuer authority at acceptance, not only issuance.
    account(i.invited_by, "coach")
    grant = grant_access(i.invited_by, actor, e)
    i.status, i.resolved_at = "approved", timezone.now()
    i.save()
    audit(actor, "accept", i)
    emit("player_invitation_accepted", actor, i, [i.parent, i.invited_by])
    return grant


def require_access(parent, team_id, player_id, scope="profile"):
    account(parent, "parent")
    grant = (
        ParentPlayer.objects.filter(parent=parent, team_id=team_id, player_id=player_id, revoked_at__isnull=True)
        .select_related("evidence__verified_by")
        .first()
    )
    if not grant or scope not in grant.scope:
        raise PermissionDenied()
    e = grant.evidence
    if (
        e.parent_id != grant.parent_id
        or e.team_id != grant.team_id
        or e.player_id != grant.player_id
        or e.verification != grant.verification
        or e.basis != grant.basis
        or e.scope != grant.scope
        or e.revoked_at
        or e.expires_at <= timezone.now()
        or not e.verification.strip()
        or not e.basis.strip()
        or not e.verified_by.is_staff
        or not e.verified_by.is_active
        or scope not in e.scope
    ):
        raise PermissionDenied()
    policy.check(parent, team_id, player_id, action=scope, basis=e.basis)
    return grant


@transaction.atomic
def revoke(actor, pk, reason):
    if not reason.strip():
        raise ValidationError("Причина обязательна")
    original = ParentPlayer.objects.get(pk=pk)
    lock_parent(original.parent)
    g = ParentPlayer.objects.select_for_update().get(pk=pk)
    if actor.pk != g.parent_id:
        account(actor, "coach")
        policy.check(actor, g.team_id, g.player_id, action="manage", basis=g.basis)
    if not g.revoked_at:
        g.revoked_at, g.revoked_by, g.reason = timezone.now(), actor, reason
        g.save()
        pending = list(
            PlayerInvitation.objects.filter(
                parent=g.parent, evidence__team_id=g.team_id, evidence__player_id=g.player_id, status="pending"
            )
        )
        for item in pending:
            item.status, item.resolved_at = "cancelled", timezone.now()
            item.save(update_fields=["status", "resolved_at"])
            emit("player_invitation_cancelled", actor, item, [item.parent, item.invited_by])
        audit(actor, "revoke", g, reason)
        emit("access_revoked", actor, g, [g.parent], resource_type="access_lifecycle")
    return g


@transaction.atomic
def notify(grant_id, event_key):
    original = ParentPlayer.objects.get(pk=grant_id)
    parent = lock_parent(original.parent)
    g = require_access(parent, original.team_id, original.player_id)
    if g.pk != original.pk:
        raise PermissionDenied()
    return AccessNotification.objects.get_or_create(recipient=parent, event_key=event_key, defaults={"grant": g})[0]


@transaction.atomic
def cancel_invitation(actor, pk):
    original = PlayerInvitation.objects.get(pk=pk)
    lock_parent(original.parent)
    item = PlayerInvitation.objects.select_for_update().get(pk=pk)
    account(actor, "coach")
    policy.check(actor, item.evidence.team_id, item.evidence.player_id, action="manage", basis=item.evidence.basis)
    if item.status != "pending":
        raise Conflict("Приглашение уже завершено")
    item.status = "expired" if item.expires_at <= timezone.now() else "cancelled"
    item.resolved_at = timezone.now()
    item.save(update_fields=["status", "resolved_at"])
    audit(actor, item.status, item)
    emit(f"player_invitation_{item.status}", actor, item, [item.parent, item.invited_by])
    return item
