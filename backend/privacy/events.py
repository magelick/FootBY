"""Transactional outbox identities. Only domain services call this module."""

import uuid

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied

from . import services
from .notification_types import MESSAGES


@transaction.atomic
def emit(kind, actor, resource, recipients, *, resource_type=None):
    if kind not in MESSAGES:
        raise ValueError("Unsupported notification event")
    key = uuid.uuid5(uuid.NAMESPACE_URL, f"footby:{resource._meta.model_name}:{resource.pk}:{kind}")
    services.audit(actor, f"notification.{kind}", resource)
    unique = {u.pk: u for u in recipients if u is not None}
    return [
        services.notify(
            u,
            key,
            resource_type or resource._meta.model_name,
            resource.pk,
            email=kind != "assessment_published",
            kind=kind,
        )
        for u in unique.values()
    ]


def email_recipients(email):
    from accounts.models import CustomUser

    return list(
        CustomUser.objects.filter(email__iexact=email, is_active=True, status="active", email_verified_at__isnull=False)
    )


def assessment_recipients(item, author):
    from accounts.models import CustomUser
    from parent_access.models import ParentPlayer
    from parent_access.services import require_access
    from teams.models import TeamCoach

    ids = set(
        TeamCoach.objects.filter(
            team_id=item.team_id,
            status="active",
            left_at__isnull=True,
            coach__roles__role="coach",
            coach__is_active=True,
            coach__status="active",
        )
        .exclude(coach=author)
        .values_list("coach_id", flat=True)
    )
    for g in ParentPlayer.objects.filter(
        team_id=item.team_id, player_id=item.player_id, revoked_at__isnull=True
    ).select_related("parent"):
        try:
            if require_access(g.parent, item.team_id, item.player_id, "assessments").pk == g.pk:
                ids.add(g.parent_id)
        except PermissionDenied:
            pass
    return list(CustomUser.objects.filter(pk__in=ids))


def expire_access_requests(queryset, limit=1000):
    from parent_access.models import PlayerAccessRequest
    from parent_access.services import lock_parent

    ids = list(
        queryset.filter(status="pending", expires_at__lte=timezone.now())
        .order_by("pk")
        .values_list("pk", flat=True)[:limit]
    )
    count = 0
    for pk in ids:
        with transaction.atomic():
            original = PlayerAccessRequest.objects.filter(pk=pk).select_related("parent").first()
            if not original:
                continue
            lock_parent(original.parent)
            row = PlayerAccessRequest.objects.select_for_update().get(pk=pk)
            if row.status == "pending" and row.expires_at <= timezone.now():
                row.status, row.resolved_at = "expired", timezone.now()
                row.save(update_fields=["status", "resolved_at"])
                emit("access_request_expired", None, row, [row.parent, row.target_coach])
                count += 1
    return count


def expire_due(limit=1000):
    from parent_access.models import PlayerAccessRequest, PlayerInvitation
    from parent_access.services import lock_parent
    from teams.models import CoachInvitation, OwnershipTransfer
    from teams.services import lock_team

    count = expire_access_requests(PlayerAccessRequest.objects.all(), limit)
    for model in (PlayerInvitation, CoachInvitation, OwnershipTransfer):
        ids = list(
            model.objects.filter(status="pending", expires_at__lte=timezone.now())
            .order_by("pk")
            .values_list("pk", flat=True)[:limit]
        )
        for pk in ids:
            with transaction.atomic():
                original = model.objects.filter(pk=pk).first()
                if not original:
                    continue
                if model is PlayerInvitation:
                    lock_parent(original.parent)
                else:
                    lock_team(original.team_id)
                row = model.objects.select_for_update().get(pk=pk)
                if row.status != "pending" or row.expires_at > timezone.now():
                    continue
                row.status, row.resolved_at = "expired", timezone.now()
                row.save(update_fields=["status", "resolved_at"])
                if model is PlayerInvitation:
                    emit("player_invitation_expired", None, row, [row.parent, row.invited_by])
                elif model is CoachInvitation:
                    emit("coach_invitation_expired", None, row, [row.created_by, *email_recipients(row.email)])
                else:
                    emit("ownership_transfer_expired", None, row, [row.created_by, row.recipient])
                count += 1
    return count
