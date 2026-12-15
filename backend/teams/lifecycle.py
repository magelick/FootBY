"""Recipient-bound lifecycle context; an invitation never authorizes a roster read."""

from django.http import Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.generics import GenericAPIView
from rest_framework.response import Response

from . import services
from .models import CoachInvitation, OwnershipTransfer, TeamCoach


def label(user):
    return f"{user.first_name} {user.last_name}".strip() or "Тренер"


def lifecycle(row, user=None):
    data = {
        "id": str(row.pk),
        "team_id": str(row.team_id),
        "team_name": row.team.name,
        "status": "expired" if row.status == "pending" and row.expires_at <= timezone.now() else row.status,
        "expires_at": row.expires_at,
        "created_at": row.created_at,
        "resolved_at": row.resolved_at,
        "sender_name": label(row.created_by),
    }
    recipient = user is not None and (
        user.email.lower() == row.email.lower() if isinstance(row, CoachInvitation) else row.recipient_id == user.pk
    )
    data["can_decide"] = bool(recipient and data["status"] == "pending")
    if isinstance(row, CoachInvitation):
        data.update(email=row.email, role="assistant")
    else:
        data.update(recipient_id=str(row.recipient_id), recipient_name=label(row.recipient))
    return data


class LifecycleOutput(serializers.Serializer):
    can_decide = serializers.BooleanField()
    id = serializers.UUIDField()
    team_id = serializers.UUIDField()
    team_name = serializers.CharField()
    status = serializers.CharField()
    expires_at = serializers.DateTimeField()
    created_at = serializers.DateTimeField()
    resolved_at = serializers.DateTimeField(allow_null=True)
    sender_name = serializers.CharField()
    email = serializers.EmailField(required=False)
    role = serializers.CharField(required=False)
    recipient_id = serializers.UUIDField(required=False)
    recipient_name = serializers.CharField(required=False)


class LifecycleDetail(GenericAPIView):
    serializer_class = LifecycleOutput
    model = CoachInvitation

    @extend_schema(responses=LifecycleOutput)
    def get(self, request, lifecycle_id):
        services.require_coach_role(request.user)
        row = get_object_or_404(self.model.objects.select_related("team", "created_by"), pk=lifecycle_id)
        recipient = (
            request.user.email.lower() == row.email.lower()
            if isinstance(row, CoachInvitation)
            else row.recipient_id == request.user.pk
        )
        sender = (
            row.created_by_id == request.user.pk
            and TeamCoach.objects.filter(
                team=row.team, coach=request.user, status="active", left_at__isnull=True
            ).exists()
        )
        primary = TeamCoach.objects.filter(
            team=row.team, coach=request.user, role="primary", status="active", left_at__isnull=True
        ).exists()
        if not (recipient or sender or primary):
            raise Http404
        return Response(lifecycle(row, request.user))


class TransferDetail(LifecycleDetail):
    model = OwnershipTransfer
