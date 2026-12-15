from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import PermissionDenied
from rest_framework.generics import GenericAPIView
from rest_framework.response import Response

from accounts.models import CustomUser

from . import services
from .models import CoachInvitation, OwnershipTransfer, Team, TeamCoach, TeamEvent, TeamPlayer
from .serializers import (
    CoachMembershipSerializer,
    InvitationResultSerializer,
    InvitationSerializer,
    PlayerMembershipSerializer,
    ReasonSerializer,
    TeamEventSerializer,
    TeamSerializer,
    TransferResultSerializer,
    TransferSerializer,
)


def visible_team(request, team_id):
    services.require_coach_role(request.user)
    team = get_object_or_404(Team, pk=team_id)
    if not TeamCoach.objects.filter(team=team, coach=request.user, status="active", left_at__isnull=True).exists():
        raise Http404
    return team


class TeamsView(GenericAPIView):
    serializer_class = TeamSerializer

    @extend_schema(operation_id="teams_list", responses=TeamSerializer(many=True))
    def get(self, request):
        services.require_coach_role(request.user)
        ids = TeamCoach.objects.filter(coach=request.user, status="active", left_at__isnull=True).values_list(
            "team_id", flat=True
        )
        rows = Team.objects.filter(pk__in=ids).order_by("created_at", "pk")
        if request.query_params.get("q"):
            rows = rows.filter(name__icontains=request.query_params["q"][:150])
        if request.query_params.get("status"):
            rows = rows.filter(status=request.query_params["status"])
        page = self.paginate_queryset(rows) if hasattr(self, "paginate_queryset") else None
        if page is not None:
            return self.get_paginated_response(TeamSerializer(page, many=True, context={"request": request}).data)
        return Response(TeamSerializer(rows, many=True, context={"request": request}).data)

    def post(self, request):
        serializer = TeamSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        team = services.create_team(request.user, serializer.validated_data)
        return Response(TeamSerializer(team, context={"request": request}).data, status=status.HTTP_201_CREATED)


class TeamView(GenericAPIView):
    serializer_class = TeamSerializer

    @extend_schema(operation_id="teams_retrieve")
    def get(self, request, team_id):
        return Response(TeamSerializer(visible_team(request, team_id), context={"request": request}).data)

    @transaction.atomic
    def patch(self, request, team_id):
        services.require_coach_role(request.user)
        team = get_object_or_404(Team.objects.select_for_update(), pk=team_id)
        if not TeamCoach.objects.filter(team=team, coach=request.user, status="active", left_at__isnull=True).exists():
            raise Http404
        if team.status != Team.Status.ACTIVE:
            raise PermissionDenied("Команда ограничена")
        serializer = TeamSerializer(team, data=request.data, partial=True, context={"request": request})
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)


class MembershipsView(GenericAPIView):
    serializer_class = CoachMembershipSerializer

    def get(self, request, team_id):
        team = visible_team(request, team_id)
        coaches = (
            TeamCoach.objects.filter(team=team, status="active").select_related("coach").order_by("role", "joined_at")
        )
        return self.get_paginated_response(
            self.paginate_queryset(
                [
                    {
                        "id": str(x.id),
                        "coach_id": str(x.coach_id),
                        "first_name": x.coach.first_name,
                        "last_name": x.coach.last_name,
                        "role": x.role,
                        "joined_at": x.joined_at,
                    }
                    for x in coaches
                ]
            )
        )


class PlayersView(GenericAPIView):
    serializer_class = PlayerMembershipSerializer

    def get(self, request, team_id):
        team = visible_team(request, team_id)
        from core.access import processing_current

        rows = (
            TeamPlayer.objects.filter(team=team, status="active").select_related("player").order_by("joined_at", "pk")
        )
        return self.get_paginated_response(
            self.paginate_queryset(
                [
                    {
                        "id": str(x.id),
                        "player_id": str(x.player_id),
                        "first_name": x.player.first_name,
                        "last_name": x.player.last_name,
                        "birth_date": x.player.birth_date,
                        "shirt_number": x.shirt_number,
                    }
                    for x in rows
                    if processing_current(team.id, x.player_id, "profile")
                ]
            )
        )


class TeamHistoryView(GenericAPIView):
    serializer_class = TeamEventSerializer

    def get(self, request, team_id):
        team = visible_team(request, team_id)
        from core.access import processing_current

        rows = TeamEvent.objects.filter(team=team).select_related("coach", "player").order_by("created_at", "pk")
        rows = [x for x in rows if x.player_id is None or processing_current(team.id, x.player_id, "profile")]
        return self.get_paginated_response(
            self.paginate_queryset(
                [
                    {
                        "id": str(x.id),
                        "actor_id": str(x.actor_id) if x.actor_id else None,
                        "coach_id": str(x.coach_id) if x.coach_id else None,
                        "player_id": str(x.player_id) if x.player_id else None,
                        "participant": (
                            f"{x.coach.first_name} {x.coach.last_name}".strip()
                            if x.coach
                            else f"{x.player.first_name} {x.player.last_name}".strip()
                            if x.player
                            else "System"
                        ),
                        "action": x.action,
                        "reason": x.reason,
                        "created_at": x.created_at,
                    }
                    for x in rows
                ]
            )
        )


class InvitationsView(GenericAPIView):
    serializer_class = InvitationResultSerializer

    def get(self, request, team_id):
        team = visible_team(request, team_id)
        services.membership(team, request.user, primary=True)
        rows = CoachInvitation.objects.filter(team=team).order_by("-created_at")
        return self.get_paginated_response(
            self.paginate_queryset(
                [
                    {"id": str(x.id), "email": x.email, "role": x.role, "status": x.status, "expires_at": x.expires_at}
                    for x in rows
                ]
            )
        )

    @extend_schema(request=InvitationSerializer, responses={201: InvitationResultSerializer})
    def post(self, request, team_id):
        serializer = InvitationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        row = services.invite(team_id, request.user, serializer.validated_data["email"])
        return Response({"id": str(row.id), "status": row.status, "expires_at": row.expires_at}, status=201)


class InvitationActionView(GenericAPIView):
    serializer_class = InvitationResultSerializer

    def post(self, request, invitation_id, action):
        row = get_object_or_404(CoachInvitation, pk=invitation_id)
        if action == "cancel":
            visible_team(request, row.team_id)
        elif request.user.email.lower() != row.email.lower():
            raise Http404
        row = services.resolve_invitation(invitation_id, request.user, action)
        return Response({"id": str(row.id), "status": row.status})


class TransfersView(GenericAPIView):
    serializer_class = TransferResultSerializer

    def get(self, request, team_id):
        team = visible_team(request, team_id)
        services.membership(team, request.user, primary=True)
        rows = OwnershipTransfer.objects.filter(team=team).order_by("-created_at")
        return self.get_paginated_response(
            self.paginate_queryset(
                [
                    {
                        "id": str(x.id),
                        "recipient_id": str(x.recipient_id),
                        "status": x.status,
                        "expires_at": x.expires_at,
                    }
                    for x in rows
                ]
            )
        )

    @extend_schema(request=TransferSerializer, responses={201: TransferResultSerializer})
    def post(self, request, team_id):
        serializer = TransferSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        recipient = get_object_or_404(CustomUser, pk=serializer.validated_data["recipient_id"])
        row = services.create_transfer(team_id, request.user, recipient, serializer.validated_data["reason"])
        return Response({"id": str(row.id), "status": row.status, "expires_at": row.expires_at}, status=201)


class TransferActionView(GenericAPIView):
    serializer_class = TransferResultSerializer

    def post(self, request, transfer_id, action):
        row = get_object_or_404(OwnershipTransfer, pk=transfer_id)
        if action == "cancel":
            visible_team(request, row.team_id)
        elif row.recipient_id != request.user.pk:
            raise Http404
        row = services.resolve_transfer(transfer_id, request.user, action)
        return Response({"id": str(row.id), "status": row.status})


class LeaveTeamView(GenericAPIView):
    serializer_class = ReasonSerializer

    def post(self, request, team_id):
        visible_team(request, team_id)
        serializer = ReasonSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        services.leave_team(team_id, request.user, serializer.validated_data["reason"])
        return Response(status=204)


class LeavePlayerView(GenericAPIView):
    serializer_class = ReasonSerializer

    def post(self, request, team_id, player_id):
        visible_team(request, team_id)
        serializer = ReasonSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        services.leave_player(team_id, player_id, request.user, serializer.validated_data["reason"])
        return Response(status=204)


class IncomingInvitationsView(GenericAPIView):
    serializer_class = InvitationResultSerializer

    def get(self, request):
        rows = CoachInvitation.objects.filter(email__iexact=request.user.email, status="pending").order_by(
            "created_at", "pk"
        )
        return self.get_paginated_response(
            self.paginate_queryset(
                [{"id": str(x.id), "role": x.role, "status": x.status, "expires_at": x.expires_at} for x in rows]
            )
        )


class IncomingTransfersView(GenericAPIView):
    serializer_class = TransferResultSerializer

    def get(self, request):
        rows = OwnershipTransfer.objects.filter(recipient=request.user, status="pending").order_by("created_at", "pk")
        return self.get_paginated_response(
            self.paginate_queryset([{"id": str(x.id), "status": x.status, "expires_at": x.expires_at} for x in rows])
        )


class ArchiveTeamView(GenericAPIView):
    serializer_class = ReasonSerializer

    def post(self, request, team_id):
        visible_team(request, team_id)
        serializer = ReasonSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        services.archive_team(team_id, request.user, serializer.validated_data["reason"])
        return Response(status=204)
