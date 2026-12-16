import uuid
from datetime import date
from io import BytesIO
from pathlib import PurePath

from django.core.files.base import ContentFile
from django.db import models, transaction
from django.http import FileResponse, Http404
from django.utils import timezone
from PIL import Image, ImageOps, UnidentifiedImageError
from rest_framework import serializers, status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.generics import GenericAPIView
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from core.access import processing_current
from core.serializers import StrictInputMixin
from teams.models import Player, TeamCoach, TeamPlayer

from .models import FileAsset, PlayerDraft, ProcessingBasis


class PlayerSerializer(StrictInputMixin, serializers.ModelSerializer):
    first_name = serializers.CharField(max_length=150, allow_blank=False)
    last_name = serializers.CharField(max_length=150, allow_blank=False)

    class Meta:
        model = Player
        fields = (
            "id",
            "first_name",
            "last_name",
            "birth_date",
            "preferred_foot",
            "positions",
            "hobbies",
            "status",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "status", "created_at", "updated_at")

    def validate_birth_date(self, value):
        if value is None or value > date.today():
            raise serializers.ValidationError("Дата рождения не может быть в будущем")
        return value

    def validate_positions(self, value):
        if not isinstance(value, list) or len(value) > 5 or any(not isinstance(x, str) or len(x) > 30 for x in value):
            raise serializers.ValidationError("Некорректные позиции")
        return value


class CreatePlayerSerializer(PlayerSerializer):
    first_name = serializers.CharField(max_length=150, allow_blank=False)
    last_name = serializers.CharField(max_length=150, allow_blank=False)
    birth_date = serializers.DateField(required=True)
    team_id = serializers.UUIDField(write_only=True)
    basis_id = serializers.UUIDField(write_only=True)

    class Meta(PlayerSerializer.Meta):
        fields = PlayerSerializer.Meta.fields + ("team_id", "basis_id")


class DraftSerializer(serializers.ModelSerializer):
    class Meta:
        model = PlayerDraft
        fields = ("id", "team", "age_group", "position_group", "created_at")
        read_only_fields = ("id", "created_at")


class PhotoSerializer(serializers.Serializer):
    file = serializers.FileField()


def coach_access(user, team_id):
    if not user.is_active or user.status != "active" or not user.roles.filter(role="coach").exists():
        return False
    return TeamCoach.objects.filter(
        team_id=team_id, team__status="active", coach=user, status="active", left_at__isnull=True
    ).exists()


def active_basis(team_id, player_id, purpose):
    now = timezone.now()
    return (
        ProcessingBasis.objects.filter(
            team_id=team_id,
            player_id=player_id,
            purpose=purpose,
            status=ProcessingBasis.Status.APPROVED,
            revoked_at__isnull=True,
            valid_from__lte=now,
        )
        .filter(models.Q(expires_at__isnull=True) | models.Q(expires_at__gt=now))
        .filter(
            (models.Q(consent__isnull=True) & ~models.Q(basis_type="consent"))
            | (
                models.Q(consent__status="granted")
                & models.Q(consent__revoked_at__isnull=True)
                & (models.Q(consent__expires_at__isnull=True) | models.Q(consent__expires_at__gt=now))
                & models.Q(consent__purpose=purpose)
                & models.Q(consent__document_version=models.F("document_version"))
                & models.Q(consent__granted_at__lte=now)
                & models.Q(consent__granted_by_id=models.F("consent__verification__representative_id"))
                & models.Q(consent__verification__verified_at__lte=now)
                & ~models.Q(consent__evidence_reference="")
                & ~models.Q(consent__verification__evidence_reference="")
                & models.Q(consent__verification__status="verified")
                & (
                    models.Q(consent__verification__expires_at__isnull=True)
                    | models.Q(consent__verification__expires_at__gt=now)
                )
            )
        )
        .exists()
    )


def visible_membership(user, player_id, *, purpose="profile", team_id=None):
    if not user.is_active or user.status != "active" or not user.roles.filter(role="coach").exists():
        return None
    memberships = TeamPlayer.objects.filter(
        player_id=player_id,
        status="active",
        left_at__isnull=True,
        team__status="active",
        team__coaches__coach=user,
        team__coaches__status="active",
        team__coaches__left_at__isnull=True,
    ).distinct()
    if team_id is not None:
        memberships = memberships.filter(team_id=team_id)
    for membership in memberships:
        if processing_current(membership.team_id, player_id, "profile") and (
            purpose == "profile" or processing_current(membership.team_id, player_id, purpose)
        ):
            return membership
    return None


def parent_membership(user, player_id, *, purpose="profile", team_id=None):
    from parent_access.models import ParentPlayer
    from parent_access.services import require_access

    grants = ParentPlayer.objects.filter(parent=user, player_id=player_id, revoked_at__isnull=True)
    if team_id is not None:
        grants = grants.filter(team_id=team_id)
    for grant in grants:
        try:
            require_access(user, grant.team_id, player_id, "media" if purpose == "photo" else purpose)
            if purpose != "profile":
                require_access(user, grant.team_id, player_id, "profile")
            return TeamPlayer.objects.filter(team_id=grant.team_id, player_id=player_id, status="active").first()
        except PermissionDenied:
            continue
    return None


class PlayersView(APIView):
    def post(self, request):
        data = CreatePlayerSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        if set(request.data) - set(data.fields):
            raise ValidationError({"detail": ["Неизвестные поля"]})
        values = data.validated_data
        team_id = values.pop("team_id")
        basis_id = values.pop("basis_id")
        if not coach_access(request.user, team_id):
            raise PermissionDenied()
        with transaction.atomic():
            now = timezone.now()
            basis = (
                ProcessingBasis.objects.select_for_update()
                .filter(
                    id=basis_id,
                    team_id=team_id,
                    player__isnull=True,
                    purpose="profile",
                    status=ProcessingBasis.Status.APPROVED,
                    revoked_at__isnull=True,
                    valid_from__lte=now,
                )
                .first()
            )
            if (
                basis is None
                or (basis.expires_at and basis.expires_at <= now)
                or not basis.document_version
                or not basis.evidence_reference
            ):
                raise ValidationError({"basis_id": ["Действующее основание отсутствует"]})
            if (basis.basis_type == "consent" and not basis.consent_id) or (
                basis.consent_id and not active_unattached_consent(basis, now)
            ):
                raise ValidationError({"basis_id": ["Согласие недействительно"]})
            player = Player.objects.create(**values)
            basis.player = player
            basis.save(update_fields=["player"])
            TeamPlayer.objects.create(
                team_id=team_id, player=player, added_by=request.user, join_reason="Первичное создание профиля"
            )
        return Response(PlayerSerializer(player).data, status=status.HTTP_201_CREATED)


def active_unattached_consent(basis, now):
    consent = basis.consent
    verification = consent.verification
    return (
        consent.purpose == basis.purpose
        and consent.document_version == basis.document_version
        and consent.granted_at <= now
        and consent.granted_by_id == verification.representative_id
        and bool(consent.evidence_reference and verification.evidence_reference)
        and verification.verified_at is not None
        and verification.verified_at <= now
        and consent.status == "granted"
        and consent.revoked_at is None
        and (consent.expires_at is None or consent.expires_at > now)
        and verification.status == "verified"
        and (verification.expires_at is None or verification.expires_at > now)
    )


class PlayerView(APIView):
    def get(self, request, player_id):
        membership = visible_membership(request.user, player_id) or parent_membership(request.user, player_id)
        if membership is None:
            raise Http404
        return Response(PlayerSerializer(membership.player).data)

    def patch(self, request, player_id):
        membership = visible_membership(request.user, player_id)
        if membership is None:
            raise Http404
        if TeamPlayer.objects.filter(player_id=player_id, status="active", left_at__isnull=True).count() > 1:
            raise PermissionDenied("Редактирование общей карточки требует согласованной процедуры")
        data = PlayerSerializer(membership.player, data=request.data, partial=True)
        data.is_valid(raise_exception=True)
        data.save()
        return Response(data.data)


class DraftsView(GenericAPIView):
    serializer_class = DraftSerializer

    def get(self, request):
        team_id = serializers.UUIDField().run_validation(request.query_params.get("team_id"))
        if not coach_access(request.user, team_id):
            raise PermissionDenied()
        rows = PlayerDraft.objects.filter(team_id=team_id).order_by("created_at", "pk")
        return self.get_paginated_response(self.get_serializer(self.paginate_queryset(rows), many=True).data)

    def post(self, request):
        data = DraftSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        team = data.validated_data["team"]
        if not coach_access(request.user, team.id):
            raise PermissionDenied()
        draft = data.save(created_by=request.user)
        return Response(DraftSerializer(draft).data, status=status.HTTP_201_CREATED)


class PhotoUploadView(APIView):
    parser_classes = (MultiPartParser,)

    def post(self, request, player_id, team_id=None):
        membership = visible_membership(request.user, player_id, purpose="photo", team_id=team_id)
        if membership is None:
            raise Http404
        data = PhotoSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        upload = data.validated_data["file"]
        if upload.size > 5 * 1024 * 1024 or upload.size == 0:
            raise ValidationError({"file": ["Недопустимый размер"]})
        if PurePath(upload.name).name != upload.name or len(upload.name) > 100 or "\\" in upload.name:
            raise ValidationError({"file": ["Недопустимое имя"]})
        if upload.content_type not in ("image/jpeg", "image/png"):
            raise ValidationError({"file": ["Недопустимый MIME"]})
        try:
            image = Image.open(upload)
            if image.width * image.height > 16_000_000:
                raise ValueError
            image.verify()
            if image.format not in ("JPEG", "PNG") or image.format.lower() != upload.content_type.split("/")[1]:
                raise ValueError
            upload.seek(0)
            with Image.open(upload) as source:
                clean = ImageOps.exif_transpose(source).convert("RGBA")
                clean.thumbnail((2048, 2048))
                clean.info.clear()
                target = BytesIO()
                clean.save(target, format="PNG")
                raw = target.getvalue()
        except (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError) as exc:
            raise ValidationError({"file": ["Недопустимое изображение"]}) from exc
        asset = FileAsset(player_id=player_id, team_id=membership.team_id, content_type="image/png", size=len(raw))
        asset.file.save(f"{uuid.uuid4().hex}.png", ContentFile(raw), save=False)
        try:
            asset.save()
        except Exception:
            asset.file.delete(save=False)
            raise
        return Response({"id": asset.id}, status=status.HTTP_201_CREATED)


class MediaView(APIView):
    def get(self, request, asset_id):
        asset = FileAsset.objects.filter(id=asset_id).first()
        if asset is None:
            raise Http404
        membership = visible_membership(request.user, asset.player_id, purpose="photo", team_id=asset.team_id)
        if membership is None or membership.team_id != asset.team_id:
            membership = parent_membership(request.user, asset.player_id, purpose="photo", team_id=asset.team_id)
        if membership is None or membership.team_id != asset.team_id:
            raise Http404
        if not TeamPlayer.objects.filter(
            team_id=asset.team_id, player_id=asset.player_id, status="active", left_at__isnull=True
        ).exists():
            raise Http404
        if not processing_current(asset.team_id, asset.player_id, "profile") or not processing_current(
            asset.team_id, asset.player_id, "photo"
        ):
            raise Http404
        response = FileResponse(asset.file.open("rb"), content_type=asset.content_type)
        response["Cache-Control"] = "private, no-store"
        response["X-Content-Type-Options"] = "nosniff"
        return response
