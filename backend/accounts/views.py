from datetime import timedelta

from django.conf import settings
from django.contrib.auth import authenticate, login, logout
from django.core.mail import send_mail
from django.db import IntegrityError, transaction
from django.http import Http404
from django.middleware.csrf import get_token
from django.utils import timezone
from drf_spectacular.utils import OpenApiResponse, extend_schema, inline_serializer
from rest_framework import serializers, status
from rest_framework.exceptions import APIException, PermissionDenied, ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import CoachProfile, CustomUser, OneTimeToken, ParentProfile, UserRole
from .serializers import (
    EmailSerializer,
    ErrorSerializer,
    LoginSerializer,
    MessageSerializer,
    RegisterSerializer,
    ResetConfirmSerializer,
    RoleSerializer,
    TokenSerializer,
    UserSerializer,
)
from .throttles import SensitiveThrottle


class Conflict(APIException):
    status_code = 409
    default_code = "conflict"
    default_detail = "Конфликт данных"


def send_token(user, purpose, *, target_email="", lifetime=timedelta(minutes=30)):
    raw = OneTimeToken.issue(user, purpose, target_email=target_email, lifetime=lifetime)
    recipient = target_email or user.email
    send_mail(
        "FootBY: подтверждение действия",
        f"{settings.FRONTEND_BASE_URL.rstrip('/')}/auth/{ {'verify': 'verify', 'reset': 'reset', 'email_change': 'email-change'}[purpose] }#token={raw}",
        settings.DEFAULT_FROM_EMAIL,
        [recipient],
    )


def consume_token(raw, purpose):
    # Lock the token row so concurrent submissions cannot both succeed on PostgreSQL.
    token = (
        OneTimeToken.objects.select_for_update()
        .select_related("user")
        .filter(
            digest=OneTimeToken.hash(raw),
            purpose=purpose,
        )
        .first()
    )
    if token is None or token.used_at or token.expires_at <= timezone.now() or not token.user.is_active:
        raise ValidationError({"token": ["Токен недействителен или просрочен"]})
    token.used_at = timezone.now()
    token.save(update_fields=["used_at"])
    return token


class CsrfView(APIView):
    permission_classes = (AllowAny,)
    throttle_classes = ()

    @extend_schema(responses={200: {"type": "object", "properties": {"csrfToken": {"type": "string"}}}})
    def get(self, request):
        return Response({"csrfToken": get_token(request)})


class RegisterView(APIView):
    permission_classes = (AllowAny,)
    throttle_classes = (SensitiveThrottle,)

    @extend_schema(
        request=RegisterSerializer,
        responses={
            201: UserSerializer,
            400: OpenApiResponse(response=ErrorSerializer, description="Invalid fields"),
            403: ErrorSerializer,
            409: OpenApiResponse(response=ErrorSerializer, description="Email conflict"),
            429: OpenApiResponse(response=ErrorSerializer, description="Rate limit"),
        },
    )
    def post(self, request):
        serializer = RegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            with transaction.atomic():
                if CustomUser.objects.filter(email__iexact=data["email"].strip()).exists():
                    raise Conflict()
                user = CustomUser.objects.create_user(**data)
                send_token(user, OneTimeToken.Purpose.VERIFY, lifetime=timedelta(hours=24))
        except IntegrityError as exc:
            raise Conflict() from exc
        return Response(UserSerializer(user).data, status=status.HTTP_201_CREATED)


class VerifyEmailView(APIView):
    permission_classes = (AllowAny,)
    throttle_classes = (SensitiveThrottle,)

    @extend_schema(
        request=TokenSerializer,
        responses={200: UserSerializer, 400: ErrorSerializer, 403: ErrorSerializer, 429: ErrorSerializer},
    )
    def post(self, request):
        data = TokenSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        with transaction.atomic():
            token = consume_token(data.validated_data["token"], OneTimeToken.Purpose.VERIFY)
            user = token.user
            user.status = CustomUser.Status.ACTIVE
            user.email_verified_at = timezone.now()
            user.save(update_fields=["status", "email_verified_at", "updated_at"])
        return Response(UserSerializer(user).data)


class LoginView(APIView):
    permission_classes = (AllowAny,)
    throttle_classes = (SensitiveThrottle,)

    @extend_schema(
        request=LoginSerializer,
        responses={
            200: UserSerializer,
            400: OpenApiResponse(response=ErrorSerializer, description="Invalid credentials"),
            403: ErrorSerializer,
            429: OpenApiResponse(response=ErrorSerializer, description="Rate limit"),
        },
    )
    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        user = authenticate(request, email=CustomUser.objects.normalize_email(data["email"]), password=data["password"])
        if user is None or user.status != CustomUser.Status.ACTIVE:
            raise ValidationError({"credentials": ["Неверные учётные данные или аккаунт не подтверждён"]})
        login(request, user)
        return Response(UserSerializer(user).data)


class LogoutView(APIView):
    @extend_schema(request=None, responses={204: None, 403: ErrorSerializer})
    def post(self, request):
        logout(request)
        return Response(status=status.HTTP_204_NO_CONTENT)


class PasswordResetView(APIView):
    permission_classes = (AllowAny,)
    throttle_classes = (SensitiveThrottle,)

    @extend_schema(
        request=EmailSerializer,
        responses={202: MessageSerializer, 400: ErrorSerializer, 403: ErrorSerializer, 429: ErrorSerializer},
    )
    def post(self, request):
        serializer = EmailSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = CustomUser.objects.filter(email__iexact=serializer.validated_data["email"], is_active=True).first()
        if user:
            send_token(user, OneTimeToken.Purpose.RESET)
        return Response({"message": "Если аккаунт существует, письмо отправлено"}, status=status.HTTP_202_ACCEPTED)


class PasswordResetConfirmView(APIView):
    permission_classes = (AllowAny,)
    throttle_classes = (SensitiveThrottle,)

    @extend_schema(
        request=ResetConfirmSerializer,
        responses={
            204: None,
            400: OpenApiResponse(response=ErrorSerializer, description="Invalid token"),
            403: ErrorSerializer,
            429: ErrorSerializer,
        },
    )
    def post(self, request):
        serializer = ResetConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            token = consume_token(serializer.validated_data["token"], OneTimeToken.Purpose.RESET)
            user = token.user
            user.set_password(serializer.validated_data["password"])
            user.save(update_fields=["password", "updated_at"])
            OneTimeToken.objects.filter(user=user, purpose=OneTimeToken.Purpose.RESET, used_at__isnull=True).update(
                used_at=timezone.now()
            )
        return Response(status=status.HTTP_204_NO_CONTENT)


class MeView(APIView):
    @extend_schema(responses={200: UserSerializer, 403: ErrorSerializer})
    def get(self, request):
        return Response(UserSerializer(request.user, context={"request": request}).data)


class UserDetailView(APIView):
    @extend_schema(responses={200: UserSerializer, 403: ErrorSerializer, 404: ErrorSerializer})
    def get(self, request, user_id):
        user = CustomUser.objects.filter(id=user_id).filter(id=request.user.id).first()
        if user is None:
            raise Http404
        return Response(UserSerializer(user).data)


class RolesView(APIView):
    @extend_schema(
        request=RoleSerializer,
        responses={201: UserSerializer, 400: ErrorSerializer, 403: ErrorSerializer, 409: ErrorSerializer},
    )
    def post(self, request):
        serializer = RoleSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        role = serializer.validated_data["role"]
        try:
            with transaction.atomic():
                if UserRole.objects.filter(user=request.user, role=role).exists():
                    raise Conflict()
                UserRole.objects.create(user=request.user, role=role)
                if role == UserRole.Role.COACH:
                    CoachProfile.objects.create(user=request.user)
                else:
                    ParentProfile.objects.create(user=request.user)
        except IntegrityError as exc:
            raise Conflict() from exc
        return Response(UserSerializer(request.user).data, status=status.HTTP_201_CREATED)


class RoleContextView(APIView):
    @extend_schema(
        responses=inline_serializer(
            "CurrentRoleContext",
            fields={"role": serializers.ChoiceField(choices=UserRole.Role.choices, allow_null=True)},
        )
    )
    def get(self, request):
        role = request.session.get("role_context")
        roles = list(request.user.roles.values_list("role", flat=True))
        return Response({"role": role if role in roles else (roles[0] if roles else None)})

    @extend_schema(
        request=RoleSerializer,
        responses={200: RoleSerializer, 400: ErrorSerializer, 403: ErrorSerializer},
    )
    def post(self, request):
        serializer = RoleSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        role = serializer.validated_data["role"]
        if not UserRole.objects.filter(user=request.user, role=role).exists():
            raise PermissionDenied("Роль не назначена")
        request.session["role_context"] = role
        return Response({"role": role})


class EmailChangeView(APIView):
    throttle_classes = (SensitiveThrottle,)

    @extend_schema(
        request=EmailSerializer,
        responses={
            202: MessageSerializer,
            400: ErrorSerializer,
            403: ErrorSerializer,
            409: OpenApiResponse(response=ErrorSerializer, description="Email conflict"),
            429: ErrorSerializer,
        },
    )
    def post(self, request):
        serializer = EmailSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = CustomUser.objects.normalize_email(serializer.validated_data["email"])
        if CustomUser.objects.filter(email=email).exists():
            raise Conflict()
        send_token(request.user, OneTimeToken.Purpose.EMAIL_CHANGE, target_email=email)
        return Response({"message": "Подтверждение отправлено"}, status=status.HTTP_202_ACCEPTED)


class EmailChangeConfirmView(APIView):
    @extend_schema(
        request=TokenSerializer,
        responses={
            200: UserSerializer,
            400: OpenApiResponse(response=ErrorSerializer, description="Invalid token"),
            403: ErrorSerializer,
            409: OpenApiResponse(response=ErrorSerializer, description="Email conflict"),
        },
    )
    def post(self, request):
        serializer = TokenSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            with transaction.atomic():
                token = consume_token(serializer.validated_data["token"], OneTimeToken.Purpose.EMAIL_CHANGE)
                if token.user_id != request.user.id:
                    raise PermissionDenied()
                user = token.user
                user.email = token.target_email
                user.email_verified_at = timezone.now()
                user.save(update_fields=["email", "email_verified_at", "updated_at"])
        except IntegrityError as exc:
            raise Conflict() from exc
        return Response(UserSerializer(user).data)


class ResendVerificationView(APIView):
    permission_classes = (AllowAny,)
    throttle_classes = (SensitiveThrottle,)

    @extend_schema(
        request=EmailSerializer, responses={202: MessageSerializer, 400: ErrorSerializer, 429: ErrorSerializer}
    )
    def post(self, request):
        serializer = EmailSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = CustomUser.objects.filter(
            email__iexact=serializer.validated_data["email"], status=CustomUser.Status.PENDING, is_active=True
        ).first()
        if user:
            with transaction.atomic():
                user = CustomUser.objects.select_for_update().get(pk=user.pk)
                if not OneTimeToken.objects.filter(
                    user=user,
                    purpose=OneTimeToken.Purpose.VERIFY,
                    created_at__gt=timezone.now() - timedelta(seconds=60),
                ).exists():
                    send_token(user, OneTimeToken.Purpose.VERIFY, lifetime=timedelta(hours=24))
        return Response({"message": "If confirmation is needed, an email will be sent"}, status=202)
