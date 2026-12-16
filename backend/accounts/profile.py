"""Own-account profile APIs. No public media URL is issued."""

import io
import uuid
from pathlib import Path

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import FileSystemStorage
from django.db import transaction
from django.http import FileResponse, Http404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema, inline_serializer
from PIL import Image, ImageOps, UnidentifiedImageError
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import CoachProfile, CustomUser, ParentProfile


def storage():
    return FileSystemStorage(location=Path(settings.PRIVATE_MEDIA_ROOT) / "coach_profiles")


class ProfileInput(serializers.Serializer):
    first_name = serializers.CharField(max_length=150)
    last_name = serializers.CharField(max_length=150)
    contact = serializers.CharField(max_length=200, allow_blank=True, required=False)
    education = serializers.CharField(max_length=4000, allow_blank=True, required=False)
    search_visible = serializers.BooleanField(required=False)


def active_role(request):
    roles = list(request.user.roles.values_list("role", flat=True))
    requested = request.query_params.get("role")
    if requested:
        if requested not in roles:
            raise PermissionDenied()
        return requested
    stored = request.session.get("role_context")
    return stored if stored in roles else "coach" if "coach" in roles else "parent" if "parent" in roles else "account"


def output(user, role):
    coach = CoachProfile.objects.filter(user=user).first() if role == "coach" else None
    parent = ParentProfile.objects.filter(user=user).first()
    return {
        "first_name": user.first_name,
        "last_name": user.last_name,
        "email": user.email,
        "contact": (coach.contact if coach else "") if role == "coach" else parent.contact if parent else "",
        "education": coach.education if coach else "",
        "has_photo": bool(coach and coach.photo),
        "search_visible": (coach.search_visible if coach else True) if role == "coach" else False,
    }


class ProfileOutput(ProfileInput):
    email = serializers.EmailField(read_only=True)
    has_photo = serializers.BooleanField(read_only=True)


class ProfileView(APIView):
    @extend_schema(responses=ProfileOutput)
    def get(self, request):
        return Response(output(request.user, active_role(request)))

    @extend_schema(request=ProfileInput, responses=ProfileOutput)
    @transaction.atomic
    def patch(self, request):
        role = active_role(request)
        data = ProfileInput(data=request.data, partial=True)
        data.is_valid(raise_exception=True)
        values = data.validated_data
        if role != "coach" and ({"education", "search_visible"} & set(values)):
            raise PermissionDenied("Настройки тренера доступны только в его рабочем пространстве")
        user = CustomUser.objects.select_for_update().get(pk=request.user.pk)
        if (
            not user.is_active
            or user.status != "active"
            or (role != "account" and not user.roles.filter(role=role).exists())
        ):
            raise PermissionDenied()
        profile = None
        if role in ("coach", "parent"):
            model = CoachProfile if role == "coach" else ParentProfile
            profile, _ = model.objects.get_or_create(user=user)
        for field in ("first_name", "last_name"):
            if field in values:
                setattr(user, field, values[field])
        user.save(update_fields=["first_name", "last_name", "updated_at"])
        if "contact" in values and profile is None:
            raise ValidationError({"contact": ["Сначала выберите роль для контактного профиля"]})
        if profile:
            changed = []
            for field in ("contact", "education", "search_visible"):
                if field in values:
                    setattr(profile, field, values[field])
                    changed.append(field)
            if changed:
                profile.save(update_fields=[*changed, "updated_at"])
        return Response(output(user, role))


class PhotoView(APIView):
    parser_classes = (MultiPartParser, FormParser)

    def profile(self, request):
        if not request.user.roles.filter(role="coach").exists():
            raise PermissionDenied()
        profile = CoachProfile.objects.filter(user=request.user).first()
        if not profile:
            raise PermissionDenied()
        return profile

    @extend_schema(responses=OpenApiTypes.BINARY)
    def get(self, request):
        profile = self.profile(request)
        if not profile.photo or not storage().exists(profile.photo):
            raise Http404
        response = FileResponse(storage().open(profile.photo, "rb"), content_type="image/png")
        response["Cache-Control"] = "no-store, private"
        response["X-Content-Type-Options"] = "nosniff"
        return response

    @extend_schema(
        request=inline_serializer("OwnProfilePhotoInput", fields={"photo": serializers.ImageField()}),
        responses=inline_serializer("OwnProfilePhotoOutput", fields={"has_photo": serializers.BooleanField()}),
    )
    def post(self, request):
        if not request.user.roles.filter(role="coach").exists():
            raise PermissionDenied()
        upload = request.FILES.get("photo")
        if not upload or upload.size > 5 * 1024 * 1024:
            raise ValidationError({"photo": ["Upload a JPEG/PNG up to 5 MB"]})
        try:
            with Image.open(upload) as image:
                if image.format not in ("JPEG", "PNG") or image.width * image.height > 16_000_000:
                    raise ValueError()
                image.load()
                normalized = ImageOps.exif_transpose(image).convert("RGBA")
                normalized.thumbnail((1024, 1024))
                result = io.BytesIO()
                normalized.save(result, format="PNG")
        except (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError) as exc:
            raise ValidationError({"photo": ["Invalid JPEG/PNG image"]}) from exc
        name = storage().save(f"{uuid.uuid4().hex}.png", ContentFile(result.getvalue()))
        try:
            with transaction.atomic():
                user = CustomUser.objects.select_for_update().get(pk=request.user.pk)
                if not user.is_active or user.status != "active" or not user.roles.filter(role="coach").exists():
                    raise PermissionDenied()
                CoachProfile.objects.get_or_create(user=user)
                profile = CoachProfile.objects.select_for_update().get(user=user)
                previous = profile.photo
                profile.photo = name
                profile.save(update_fields=["photo", "updated_at"])
                if previous:
                    transaction.on_commit(lambda: storage().delete(previous))
        except Exception:
            storage().delete(name)
            raise
        return Response({"has_photo": True})

    @extend_schema(request=None, responses={204: None})
    @transaction.atomic
    def delete(self, request):
        self.profile(request)
        profile = CoachProfile.objects.select_for_update().get(user=request.user)
        previous = profile.photo
        profile.photo = ""
        profile.save(update_fields=["photo", "updated_at"])
        if previous:
            transaction.on_commit(lambda: storage().delete(previous))
        return Response(status=204)
