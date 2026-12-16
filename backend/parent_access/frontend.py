"""Read models bind current operator proof, current primary authority and purpose."""

from django.db import transaction
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied
from rest_framework.generics import GenericAPIView
from rest_framework.response import Response

from players.api import PlayerSerializer
from players.models import FileAsset
from teams.models import Player, Team

from . import policy, services
from .api import GrantOutput
from .models import AccessEvidence, ParentPlayer, PlayerAccessRequest, PlayerInvitation


def effective_scope(grant):
    result = []
    for scope in ("profile", "assessments", "media"):
        try:
            if services.require_access(grant.parent, grant.team_id, grant.player_id, scope).pk == grant.pk:
                result.append(scope)
        except PermissionDenied:
            pass
    return result


def primary(user, team_id, player_id):
    services.account(user, "coach")
    policy.check(user, team_id, player_id, action="manage", basis="")


class EvidenceOutput(serializers.Serializer):
    id = serializers.UUIDField()
    team_id = serializers.UUIDField()
    player_id = serializers.UUIDField()
    parent_name = serializers.CharField()
    contact = serializers.EmailField()
    child_name = serializers.CharField()
    team_name = serializers.CharField()
    scope = serializers.ListField(child=serializers.CharField())
    expires_at = serializers.DateTimeField()


class EvidenceChoices(GenericAPIView):
    serializer_class = EvidenceOutput

    @transaction.atomic
    def get(self, request):
        services.account(request.user, "coach")
        request_id = request.query_params.get("request_id")
        if request_id:
            request_id = serializers.UUIDField().run_validation(request_id)
            item = get_object_or_404(PlayerAccessRequest, pk=request_id, target_coach=request.user)
            rows = AccessEvidence.objects.filter(parent=item.parent)
        else:
            team_id = serializers.UUIDField().run_validation(request.query_params.get("team_id"))
            player_id = serializers.UUIDField().run_validation(request.query_params.get("player_id"))
            primary(request.user, team_id, player_id)
            rows = AccessEvidence.objects.filter(team_id=team_id, player_id=player_id)
        output = []
        for row in rows.select_related("parent", "verified_by").order_by("created_at", "pk"):
            try:
                e = services.evidence_for(row.pk)
                primary(request.user, e.team_id, e.player_id)
                if request_id and (
                    (item.team_id and item.team_id != e.team_id) or (item.player_id and item.player_id != e.player_id)
                ):
                    continue
            except PermissionDenied:
                continue
            player = Player.objects.get(pk=e.player_id)
            output.append(
                {
                    "id": e.pk,
                    "team_id": e.team_id,
                    "player_id": e.player_id,
                    "parent_name": f"{e.parent.first_name} {e.parent.last_name}".strip(),
                    "contact": e.parent.email,
                    "child_name": f"{player.first_name} {player.last_name}".strip(),
                    "team_name": Team.objects.get(pk=e.team_id).name,
                    "scope": e.scope,
                    "expires_at": e.expires_at,
                }
            )
        page = self.paginate_queryset(output)
        return self.get_paginated_response(self.get_serializer(page, many=True).data)


class GrantReadOutput(GrantOutput):
    effective_scope = serializers.SerializerMethodField()
    parent_name = serializers.SerializerMethodField()
    child_name = serializers.SerializerMethodField()
    status = serializers.SerializerMethodField()

    def get_effective_scope(self, obj) -> list[str]:
        return effective_scope(obj)

    def get_parent_name(self, obj) -> str:
        return f"{obj.parent.first_name} {obj.parent.last_name}".strip()

    def get_child_name(self, obj) -> str:
        # Revoked/historical rows never become a personal-data read capability.
        if "profile" not in effective_scope(obj):
            return "Карточка с ограниченным доступом"
        player = Player.objects.filter(pk=obj.player_id).first()
        return f"{player.first_name} {player.last_name}".strip() if player else "Карточка недоступна"

    def get_status(self, obj) -> str:
        return "revoked" if obj.revoked_at else "active" if effective_scope(obj) else "inactive"

    class Meta(GrantOutput.Meta):
        fields = GrantOutput.Meta.fields + ("parent_name", "child_name", "effective_scope", "status", "reason")
        read_only_fields = fields


class OwnGrants(GenericAPIView):
    serializer_class = GrantReadOutput

    def get(self, request):
        services.account(request.user, "parent")
        rows = ParentPlayer.objects.filter(parent=request.user).select_related("parent").order_by("-created_at", "pk")
        page = self.paginate_queryset(rows)
        return self.get_paginated_response(self.get_serializer(page, many=True).data)


class InvitationReadOutput(serializers.ModelSerializer):
    team_id = serializers.UUIDField(source="evidence.team_id")
    player_id = serializers.UUIDField(source="evidence.player_id")
    status = serializers.SerializerMethodField()

    def get_status(self, row) -> str:
        return "expired" if row.status == "pending" and row.expires_at <= timezone.now() else row.status

    class Meta:
        model = PlayerInvitation
        fields = ("id", "target_email", "team_id", "player_id", "status", "created_at", "expires_at", "resolved_at")
        read_only_fields = fields


def invitation_rows(request):
    result = []
    rows = PlayerInvitation.objects.select_related("evidence").order_by("-created_at", "pk")
    for row in rows:
        if row.parent_id == request.user.pk:
            services.account(request.user, "parent")
            result.append(row.pk)
        else:
            try:
                primary(request.user, row.evidence.team_id, row.evidence.player_id)
                result.append(row.pk)
            except PermissionDenied:
                pass
    return rows.filter(pk__in=result)


class ParentCardOutput(PlayerSerializer):
    team_id = serializers.UUIDField()
    team_name = serializers.CharField()
    photo_id = serializers.UUIDField(allow_null=True)
    grant_id = serializers.UUIDField()
    effective_scope = serializers.ListField(child=serializers.CharField())

    class Meta(PlayerSerializer.Meta):
        fields = PlayerSerializer.Meta.fields + ("team_id", "team_name", "photo_id", "grant_id", "effective_scope")


class ParentCard(GenericAPIView):
    serializer_class = ParentCardOutput

    def get(self, request, player_id):
        team_id = serializers.UUIDField().run_validation(request.query_params.get("team_id"))
        grant = services.require_access(request.user, team_id, player_id, "profile")
        scopes = effective_scope(grant)
        asset = (
            FileAsset.objects.filter(team_id=team_id, player_id=player_id).order_by("-created_at", "-pk").first()
            if "media" in scopes
            else None
        )
        return Response(
            dict(
                **PlayerSerializer(get_object_or_404(Player, pk=player_id)).data,
                team_id=team_id,
                team_name=Team.objects.get(pk=team_id).name,
                photo_id=asset.pk if asset else None,
                grant_id=grant.pk,
                effective_scope=scopes,
            )
        )


class ParentMedia(GenericAPIView):
    def get(self, request, asset_id):
        asset = get_object_or_404(FileAsset, pk=asset_id)
        services.require_access(request.user, asset.team_id, asset.player_id, "profile")
        services.require_access(request.user, asset.team_id, asset.player_id, "media")
        response = FileResponse(asset.file.open("rb"), content_type=asset.content_type)
        response["Cache-Control"] = "no-store, private"
        response["X-Content-Type-Options"] = "nosniff"
        return response
