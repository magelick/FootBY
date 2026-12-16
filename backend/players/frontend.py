"""Scoped card metadata and existing authority selection; no public player search."""

from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied
from rest_framework.generics import GenericAPIView
from rest_framework.response import Response

from core.access import processing_current
from teams.models import Player, TeamCoach, TeamPlayer
from teams.views import visible_team

from .api import DraftSerializer, PhotoUploadView, PlayerSerializer, active_unattached_consent, coach_access
from .models import FileAsset, PlayerDraft, ProcessingBasis


def scoped_player(request, team_id, player_id):
    team = visible_team(request, team_id)
    if team.status != "active" or not processing_current(team.pk, player_id, "profile"):
        raise Http404
    row = get_object_or_404(
        TeamPlayer.objects.select_related("player"),
        team=team,
        player_id=player_id,
        status="active",
        left_at__isnull=True,
    )
    return team, row.player


class BasisOutput(serializers.Serializer):
    id = serializers.UUIDField()
    purpose = serializers.CharField()
    basis_type = serializers.CharField()
    document_version = serializers.CharField()
    expires_at = serializers.DateTimeField(allow_null=True)


def available_basis(row):
    now = timezone.now()
    return (
        row.status == "approved"
        and row.revoked_at is None
        and row.valid_from <= now
        and (not row.expires_at or row.expires_at > now)
        and bool(row.document_version and row.evidence_reference)
        and (active_unattached_consent(row, now) if row.consent_id else row.basis_type != "consent")
    )


class AvailableBases(GenericAPIView):
    serializer_class = BasisOutput

    def get(self, request, team_id):
        team = visible_team(request, team_id)
        if team.status != "active":
            raise PermissionDenied()
        rows = [
            r
            for r in ProcessingBasis.objects.filter(team=team, player__isnull=True, purpose="profile")
            .select_related("consent__verification")
            .order_by("valid_from", "pk")
            if available_basis(r)
        ]
        page = self.paginate_queryset(rows)
        return self.get_paginated_response(self.get_serializer(page, many=True).data)


class CardOutput(PlayerSerializer):
    team_id = serializers.UUIDField()
    team_name = serializers.CharField()
    can_edit = serializers.BooleanField()
    can_photo = serializers.BooleanField()
    can_assess = serializers.BooleanField()
    can_manage_access = serializers.BooleanField()
    photo_id = serializers.UUIDField(allow_null=True)

    class Meta(PlayerSerializer.Meta):
        fields = PlayerSerializer.Meta.fields + (
            "team_id",
            "team_name",
            "can_edit",
            "can_photo",
            "can_assess",
            "can_manage_access",
            "photo_id",
        )


class PlayerCard(GenericAPIView):
    serializer_class = CardOutput

    def get(self, request, team_id, player_id):
        team, player = scoped_player(request, team_id, player_id)
        can_photo = processing_current(team.pk, player.pk, "photo")
        photo = (
            FileAsset.objects.filter(team=team, player=player).order_by("-created_at", "-pk").first()
            if can_photo
            else None
        )
        return Response(
            {
                **PlayerSerializer(player).data,
                "team_id": str(team.pk),
                "team_name": team.name,
                "can_edit": TeamPlayer.objects.filter(player=player, status="active", left_at__isnull=True).count()
                == 1,
                "can_photo": can_photo,
                "can_assess": processing_current(team.pk, player.pk, "assessment"),
                "can_manage_access": TeamCoach.objects.filter(
                    team=team, coach=request.user, role="primary", status="active", left_at__isnull=True
                ).exists(),
                "photo_id": str(photo.pk) if photo else None,
            }
        )

    @transaction.atomic
    def patch(self, request, team_id, player_id):
        # Context is bound to the selected team, not whichever membership happens to be first.
        _team, player = scoped_player(request, team_id, player_id)
        player = Player.objects.select_for_update().get(pk=player.pk)
        if TeamPlayer.objects.filter(player=player, status="active", left_at__isnull=True).count() != 1:
            raise PermissionDenied("Редактирование общей карточки требует согласованной процедуры")
        data = PlayerSerializer(player, data=request.data, partial=True)
        data.is_valid(raise_exception=True)
        data.save()
        return self.get(request, team_id, player_id)


class DraftDetail(GenericAPIView):
    serializer_class = DraftSerializer

    def get(self, request, draft_id):
        draft = get_object_or_404(PlayerDraft, pk=draft_id)
        if not coach_access(request.user, draft.team_id):
            raise Http404
        return Response(self.get_serializer(draft).data)


class ScopedPhotoUpload(PhotoUploadView):
    def post(self, request, team_id, player_id):
        return super().post(request, player_id, team_id=team_id)
