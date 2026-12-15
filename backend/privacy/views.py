from django.http import Http404
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import generics
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from . import services
from .integration import domain
from .models import AccountDeletionRequest, AuditLog, Consent, DataSubjectRequest, Notification, ProcessingBasis
from .serializers import (
    AuditSerializer,
    BasisSerializer,
    ConsentSerializer,
    DeleteConfirmationSerializer,
    DeletionSerializer,
    NotificationSerializer,
    ResultSerializer,
    SubjectRequestSerializer,
)


def is_operator(user):
    return user.is_active and user.has_perm("privacy.change_datasubjectrequest")


class ConsentList(generics.ListCreateAPIView):
    serializer_class = ConsentSerializer

    def get_queryset(self):
        qs = Consent.objects.order_by("-created_at", "id")
        return qs if is_operator(self.request.user) else qs.filter(representative=self.request.user)

    def perform_create(self, serializer):
        serializer.instance = services.grant_consent(self.request.user, serializer.validated_data)


class ConsentRevoke(APIView):
    @extend_schema(request=None, responses=ConsentSerializer)
    def post(self, request, pk):
        qs = Consent.objects.all()
        if not is_operator(request.user):
            qs = qs.filter(representative=request.user)
        if not qs.filter(pk=pk).exists():
            raise Http404
        return Response(ConsentSerializer(services.revoke_consent(request.user, pk)).data)


class BasisList(generics.ListCreateAPIView):
    serializer_class = BasisSerializer

    def get_queryset(self):
        services.operator(self.request.user)
        return ProcessingBasis.objects.order_by("-created_at", "id")

    def perform_create(self, serializer):
        serializer.instance = services.grant_basis(self.request.user, serializer.validated_data)


class BasisRevoke(APIView):
    @extend_schema(request=None, responses=BasisSerializer)
    def post(self, request, pk):
        services.operator(request.user)
        if not ProcessingBasis.objects.filter(pk=pk).exists():
            raise Http404
        return Response(BasisSerializer(services.revoke_basis(request.user, pk)).data)


class SubjectRequests(generics.ListCreateAPIView):
    serializer_class = SubjectRequestSerializer

    def get_queryset(self):
        qs = DataSubjectRequest.objects.order_by("-created_at", "id")
        if is_operator(self.request.user):
            return qs
        ids = [
            item.pk
            for item in qs.filter(requester=self.request.user)
            if domain().can_represent(self.request.user, item.subject_id)
        ]
        return qs.filter(pk__in=ids)

    def perform_create(self, serializer):
        serializer.instance = services.create_subject_request(self.request.user, **serializer.validated_data)


class SubjectRequestDetail(generics.RetrieveAPIView):
    serializer_class = SubjectRequestSerializer

    def get_queryset(self):
        qs = DataSubjectRequest.objects.all()
        if is_operator(self.request.user):
            return qs
        ids = [
            item.pk
            for item in qs.filter(requester=self.request.user)
            if domain().can_represent(self.request.user, item.subject_id)
        ]
        return qs.filter(pk__in=ids)


class ResolveRequest(APIView):
    @extend_schema(request=ResultSerializer, responses=SubjectRequestSerializer)
    def post(self, request, pk):
        services.operator(request.user)
        if not DataSubjectRequest.objects.filter(pk=pk).exists():
            raise Http404
        serializer = ResultSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return Response(
            SubjectRequestSerializer(services.resolve_request(request.user, pk, **serializer.validated_data)).data
        )


class DeleteAccount(APIView):
    @extend_schema(responses={200: {"type": "object"}})
    def get(self, request):
        return Response(
            {
                "impact": domain().account_impact(request.user),
                "consequences": "Сессии прекращаются; членство прекращается, бесхозные команды ограничиваются. Данные детей проходят отдельную проверку хранения; передача возможна только подтверждённому преемнику.",
            }
        )

    @extend_schema(request=DeleteConfirmationSerializer, responses={202: DeletionSerializer})
    def post(self, request):
        serializer = DeleteConfirmationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return Response(DeletionSerializer(services.delete_account(request.user)).data, status=202)


class Deletions(generics.ListAPIView):
    serializer_class = DeletionSerializer

    def get_queryset(self):
        services.operator(self.request.user)
        return AccountDeletionRequest.objects.order_by("due_at", "id")


class FinalizeDeletion(APIView):
    @extend_schema(request=ResultSerializer, responses=DeletionSerializer)
    def post(self, request, pk):
        services.operator(request.user)
        if not AccountDeletionRequest.objects.filter(pk=pk).exists():
            raise Http404
        serializer = ResultSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return Response(
            DeletionSerializer(services.finalize_deletion(request.user, pk, **serializer.validated_data)).data
        )


class ReconcileDeletion(APIView):
    @extend_schema(request=None, responses=DeletionSerializer)
    def post(self, request, pk):
        services.operator(request.user)
        if not AccountDeletionRequest.objects.filter(pk=pk).exists():
            raise Http404
        return Response(DeletionSerializer(services.reconcile_deletion(request.user, pk)).data)


class AuditList(generics.ListAPIView):
    serializer_class = AuditSerializer

    def get_queryset(self):
        if not self.request.user.has_perm("privacy.view_auditlog"):
            raise PermissionDenied()
        return AuditLog.objects.order_by("-created_at", "id")


class NotificationList(generics.ListAPIView):
    serializer_class = NotificationSerializer

    def get_queryset(self):
        # Filter BEFORE pagination; never emit stale references, counts or payload.
        ids = [
            item.pk
            for item in Notification.objects.filter(recipient=self.request.user)
            if services.visible_notification(item, self.request.user)
        ]
        return Notification.objects.filter(pk__in=ids).order_by("-created_at", "id")


class NotificationRead(APIView):
    @extend_schema(request=None, responses=NotificationSerializer)
    def post(self, request, pk):
        item = Notification.objects.filter(pk=pk, recipient=request.user).first()
        if item is None or not services.visible_notification(item, request.user):
            raise Http404
        if not item.read_at:
            item.read_at = timezone.now()
            item.save(update_fields=["read_at"])
        return Response(NotificationSerializer(item).data)
