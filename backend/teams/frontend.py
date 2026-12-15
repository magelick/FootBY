"""Team-scoped read models and primary-only membership termination for FE-03."""

from django.db import transaction
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from assessments.models import Assessment
from core.access import processing_current
from parent_access.models import PlayerAccessRequest
from players.api import PlayerSerializer

from . import services
from .models import OwnershipTransfer, Team, TeamCoach, TeamEvent, TeamPlayer
from .serializers import ReasonSerializer


def name(user):
    return f"{user.first_name} {user.last_name}".strip() or "Account unavailable"


def lawful_members(team):
    return [
        row
        for row in TeamPlayer.objects.filter(team=team, status="active", left_at__isnull=True).select_related("player")
        if processing_current(team.pk, row.player_id, "profile")
    ]


class RemoveAssistant(APIView):
    @extend_schema(request=ReasonSerializer, responses={204: None})
    @transaction.atomic
    def post(self, request, team_id, member_id):
        services.require_coach_role(request.user)
        team = get_object_or_404(
            Team.objects.select_for_update().filter(
                pk__in=TeamCoach.objects.filter(coach=request.user, status="active", left_at__isnull=True).values(
                    "team_id"
                )
            ),
            pk=team_id,
        )
        services.membership(team, request.user, primary=True)
        if team.status != "active":
            raise PermissionDenied("Team is restricted")
        member = get_object_or_404(
            TeamCoach.objects.select_for_update(),
            team=team,
            pk=member_id,
            status="active",
            left_at__isnull=True,
            role="assistant",
        )
        data = ReasonSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        member.status, member.left_at = "ended", timezone.now()
        member.save(update_fields=["status", "left_at"])
        OwnershipTransfer.objects.filter(team=team, recipient=member.coach, status="pending").update(
            status="cancelled", resolved_at=timezone.now()
        )
        TeamEvent.objects.create(
            team=team, actor=request.user, coach=member.coach, action="coach_left", reason=data.validated_data["reason"]
        )
        return Response(status=204)


class DashboardOutput(serializers.Serializer):
    teams = serializers.IntegerField()
    players = serializers.IntegerField()
    pending_requests = serializers.IntegerField()
    latest = serializers.ListField(child=serializers.DictField())


class Dashboard(APIView):
    @extend_schema(responses=DashboardOutput)
    def get(self, request, team_id):
        from .views import visible_team

        team = visible_team(request, team_id)
        if team.status != "active":
            raise PermissionDenied("Team is restricted")
        roster = lawful_members(team)
        names = {row.player_id: f"{row.player.first_name} {row.player.last_name}".strip() for row in roster}
        allowed = [player_id for player_id in names if processing_current(team.pk, player_id, "assessment")]
        latest = (
            Assessment.objects.filter(team_id=team.pk, player_id__in=allowed, version__status="approved")
            .filter(Q(status="draft") | Q(status="published", is_current=True))
            .select_related("author", "version")
            .order_by("-created_at", "-pk")[:10]
        )
        return Response(
            {
                "teams": Team.objects.filter(
                    pk__in=TeamCoach.objects.filter(coach=request.user, status="active").values("team_id")
                ).count(),
                "players": len(roster),
                "pending_requests": PlayerAccessRequest.objects.filter(
                    target_coach=request.user,
                    status="pending",
                    expires_at__gt=timezone.now(),
                    parent__is_active=True,
                    parent__status="active",
                ).count(),
                "latest": [
                    {
                        "id": str(row.pk),
                        "player_id": str(row.player_id),
                        "player_name": names[row.player_id],
                        "status": row.status,
                        "tested_on": row.tested_on,
                        "author": name(row.author),
                        "version": row.version.label,
                    }
                    for row in latest
                ],
            }
        )


class PlayerPreviewOutput(PlayerSerializer):
    team_id = serializers.UUIDField(read_only=True)
    team_name = serializers.CharField(read_only=True)

    class Meta(PlayerSerializer.Meta):
        fields = PlayerSerializer.Meta.fields + ("team_id", "team_name")


class PlayerPreview(APIView):
    @extend_schema(responses=PlayerPreviewOutput)
    def get(self, request, team_id, player_id):
        from .views import visible_team

        team = visible_team(request, team_id)
        if team.status != "active":
            raise PermissionDenied("Team is restricted")
        row = get_object_or_404(
            TeamPlayer.objects.select_related("player"),
            team=team,
            player_id=player_id,
            status="active",
            left_at__isnull=True,
        )
        if not processing_current(team.pk, player_id, "profile"):
            raise Http404
        return Response({**PlayerSerializer(row.player).data, "team_id": str(team.pk), "team_name": team.name})
