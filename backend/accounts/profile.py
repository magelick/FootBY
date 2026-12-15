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


def output(user):
    coach = CoachProfile.objects.filter(user=user).first()
    parent = ParentProfile.objects.filter(user=user).first()
    return {
        "first_name": user.first_name,
        "last_name": user.last_name,
        "email": user.email,
        "contact": coach.contact if coach else parent.contact if parent else "",
        "education": coach.education if coach else "",
        "has_photo": bool(coach and coach.photo),
    }


class ProfileOutput(ProfileInput):
    email = serializers.EmailField(read_only=True)
    has_photo = serializers.BooleanField(read_only=True)


class ProfileView(APIView):
    @extend_schema(responses=ProfileOutput)
    def get(self, request):
        return Response(output(request.user))

    @extend_schema(request=ProfileInput, responses=ProfileOutput)
    @transaction.atomic
    def patch(self, request):
        data = ProfileInput(data=request.data, partial=True)
        data.is_valid(raise_exception=True)
        values = data.validated_data
        user = CustomUser.objects.select_for_update().get(pk=request.user.pk)
        for field in ("first_name", "last_name"):
            if field in values:
                setattr(user, field, values[field])
        user.save(update_fields=["first_name", "last_name", "updated_at"])
        if "contact" in values:
            for model in (CoachProfile, ParentProfile):
                model.objects.filter(user=user).update(contact=values["contact"])
        if "education" in values:
            profile = CoachProfile.objects.filter(user=user).first()
            if not profile:
                raise ValidationError({"education": ["Only a coach profile has education"]})
            profile.education = values["education"]
            profile.save(update_fields=["education", "updated_at"])
        return Response(output(user))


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
        self.profile(request)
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
                profile = CoachProfile.objects.select_for_update().get(user=request.user)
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
