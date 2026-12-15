from collections.abc import Mapping

from django.db.models import Q
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response

from accounts.models import CustomUser
from accounts.serializers import ErrorSerializer

from . import services
from .models import AccessEvidence, AccessNotification, ParentPlayer, PlayerAccessRequest


class StrictSerializer(serializers.Serializer):
    def to_internal_value(self, data):
        if not isinstance(data, Mapping):
            raise serializers.ValidationError({"fields": "Ожидается JSON объект"})
        if set(data) - set(self.fields):
            raise serializers.ValidationError({"fields": "Неизвестные поля"})
        return super().to_internal_value(data)


class RequestInput(StrictSerializer):
    target_coach = serializers.PrimaryKeyRelatedField(queryset=CustomUser.objects.all(), source="coach")
    team_id = serializers.UUIDField(required=False)
    player_id = serializers.UUIDField(required=False)
    message = serializers.CharField(required=False, allow_blank=True, max_length=1000)


class EvidenceInput(StrictSerializer):
    evidence_id = serializers.UUIDField()


class ReasonInput(StrictSerializer):
    reason = serializers.CharField(max_length=500)


class TokenInput(StrictSerializer):
    token = serializers.CharField(max_length=128)


class EmptyInput(StrictSerializer):
    pass


class RequestOutput(serializers.ModelSerializer):
    class Meta:
        model = PlayerAccessRequest
        fields = (
            "id",
            "parent",
            "target_coach",
            "team_id",
            "player_id",
            "message",
            "status",
            "created_at",
            "expires_at",
            "resolved_at",
            "resolved_by",
        )
        read_only_fields = fields


class GrantOutput(serializers.ModelSerializer):
    class Meta:
        model = ParentPlayer
        fields = (
            "id",
            "team_id",
            "player_id",
            "scope",
            "granted_at",
            "revoked_at",
        )
        read_only_fields = fields


class CoachOutput(serializers.Serializer):
    id = serializers.UUIDField()
    first_name = serializers.CharField()
    last_name = serializers.CharField()


class InvitationOutput(serializers.Serializer):
    id = serializers.UUIDField()
    token = serializers.CharField()


class NotificationOutput(serializers.ModelSerializer):
    class Meta:
        model = AccessNotification
        fields = (
            "id",
            "event_key",
            "created_at",
        )
        read_only_fields = fields


def validated(cls, request):
    s = cls(data=request.data)
    s.is_valid(raise_exception=True)
    return s.validated_data


class PrivateViewSet(viewsets.GenericViewSet):
    lookup_value_converter = "uuid"

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        response["Cache-Control"] = "no-store, private"
        return response


class Requests(PrivateViewSet):
    serializer_class = RequestOutput

    def get_queryset(self):
        # Expiration is checked on reads too; no scheduler is required.
        qs = PlayerAccessRequest.objects.filter(Q(parent=self.request.user) | Q(target_coach=self.request.user))
        qs.filter(status="pending", expires_at__lte=timezone.now()).update(status="expired", resolved_at=timezone.now())
        return qs.order_by("-created_at")

    def list(self, request):
        page = self.paginate_queryset(self.get_queryset())
        return self.get_paginated_response(self.get_serializer(page, many=True).data)

    def retrieve(self, request, pk=None):
        return Response(self.get_serializer(self.get_object()).data)

    @extend_schema(
        request=RequestInput,
        responses={
            201: RequestOutput,
            400: ErrorSerializer,
            403: ErrorSerializer,
            409: ErrorSerializer,
            429: ErrorSerializer,
        },
    )
    def create(self, request):
        r = services.create_request(request.user, **validated(RequestInput, request))
        return Response(RequestOutput(r).data, status=201)

    @extend_schema(request=EvidenceInput, responses={200: RequestOutput})
    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        self.get_object()
        r = services.resolve_request(request.user, pk, "approve", **validated(EvidenceInput, request))
        return Response(RequestOutput(r).data)

    @extend_schema(request=EmptyInput, responses={200: RequestOutput})
    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        self.get_object()
        validated(EmptyInput, request)
        return Response(RequestOutput(services.resolve_request(request.user, pk, "reject")).data)

    @extend_schema(request=EmptyInput, responses={200: RequestOutput})
    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        self.get_object()
        validated(EmptyInput, request)
        return Response(RequestOutput(services.resolve_request(request.user, pk, "cancel")).data)


class Children(PrivateViewSet):
    serializer_class = GrantOutput

    def get_queryset(self):
        ids = []
        for g in ParentPlayer.objects.filter(parent=self.request.user, revoked_at__isnull=True):
            try:
                services.require_access(self.request.user, g.team_id, g.player_id)
                ids.append(g.pk)
            except PermissionDenied:
                continue
        return ParentPlayer.objects.filter(pk__in=ids).order_by("created_at")

    def list(self, request):
        page = self.paginate_queryset(self.get_queryset())
        return self.get_paginated_response(self.get_serializer(page, many=True).data)

    def retrieve(self, request, pk=None):
        return Response(self.get_serializer(self.get_object()).data)


class Grants(PrivateViewSet):
    serializer_class = GrantOutput

    def get_queryset(self):
        # Revoke resolves actor authority in the service. No unfiltered GET route.
        return ParentPlayer.objects.all()

    @extend_schema(request=ReasonInput, responses={200: GrantOutput})
    @action(detail=True, methods=["post"])
    def revoke(self, request, pk=None):
        g = self.get_object()
        return Response(GrantOutput(services.revoke(request.user, g.pk, **validated(ReasonInput, request))).data)


class Invitations(PrivateViewSet):
    serializer_class = InvitationOutput

    @extend_schema(request=EvidenceInput, responses={201: InvitationOutput})
    def create(self, request):
        data = validated(EvidenceInput, request)
        if not AccessEvidence.objects.filter(pk=data["evidence_id"]).exists():
            raise ValidationError("Подтверждение недоступно")
        i, raw = services.invite(request.user, data["evidence_id"])
        return Response({"id": i.pk, "token": raw}, status=201)

    @extend_schema(request=TokenInput, responses={200: GrantOutput, 400: ErrorSerializer, 409: ErrorSerializer})
    @action(detail=False, methods=["post"])
    def accept(self, request):
        g = services.accept(request.user, validated(TokenInput, request)["token"])
        if g is None:
            raise ValidationError("Приглашение просрочено")
        return Response(GrantOutput(g).data)


class Coaches(PrivateViewSet):
    serializer_class = CoachOutput

    def list(self, request):
        services.account(request.user, "parent")
        q = request.query_params.get("q", "")[:150]
        qs = services.visible_coaches().filter(Q(coach__first_name__icontains=q) | Q(coach__last_name__icontains=q))
        page = self.paginate_queryset(qs)
        return self.get_paginated_response(CoachOutput([x.coach for x in page], many=True).data)


class Notifications(PrivateViewSet):
    serializer_class = NotificationOutput

    def list(self, request):
        visible = []
        for n in (
            AccessNotification.objects.filter(recipient=request.user).select_related("grant").order_by("-created_at")
        ):
            try:
                g = services.require_access(request.user, n.grant.team_id, n.grant.player_id)
                if g.pk == n.grant_id:
                    visible.append(n.pk)
            except PermissionDenied:
                continue
        page = self.paginate_queryset(AccessNotification.objects.filter(pk__in=visible).order_by("-created_at"))
        return self.get_paginated_response(self.get_serializer(page, many=True).data)


class PlayerGrants(PrivateViewSet):
    serializer_class = GrantOutput

    def list(self, request, player_id=None):
        from .policy import check

        team_id = serializers.UUIDField().run_validation(request.query_params.get("team_id"))
        check(request.user, team_id, player_id, action="manage", basis="")
        rows = ParentPlayer.objects.filter(team_id=team_id, player_id=player_id).order_by("created_at", "pk")
        page = self.paginate_queryset(rows)
        return self.get_paginated_response(self.get_serializer(page, many=True).data)
