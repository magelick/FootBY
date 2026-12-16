"""Representative privacy actions remain separate from optional viewing grants."""

from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.generics import GenericAPIView
from rest_framework.response import Response

from core.access import processing_current
from parent_access.api import EvidenceInput, StrictSerializer
from parent_access.frontend import effective_scope
from parent_access.models import AccessEvidence, ParentPlayer
from parent_access.services import account, evidence_for, lock_parent
from players.models import Consent as PlayerConsent
from players.models import ProcessingBasis as PlayerBasis
from teams.models import Player, TeamPlayer

from . import services
from .integration import domain
from .models import Consent, InformationDocument
from .serializers import ConsentSerializer
from .views import SubjectRequests


def current_document(doc, config):
    return bool(
        doc.acceptance_enabled
        and doc.review_at > timezone.now()
        and doc.approved_at <= timezone.now()
        and doc.approved_by.is_active
        and doc.approved_by.is_staff
        and doc.approved_by.has_perm("privacy.add_informationdocument")
        and doc.purpose in config.get("purposes", [])
        and doc.version in config.get("documents", [])
    )


def configured_policy():
    try:
        return services.policy()
    except ValidationError:
        return {}


def active_context(e):
    return TeamPlayer.objects.filter(
        team_id=e.team_id, player_id=e.player_id, team__status="active", status="active", left_at__isnull=True
    ).exists()


def own_evidence(user, pk, *, active=False):
    account(user, "parent")
    if not AccessEvidence.objects.filter(pk=pk, parent=user).exists():
        raise PermissionDenied()
    e = evidence_for(pk, user)
    if active and not active_context(e):
        raise PermissionDenied()
    return e


def label(e):
    g = ParentPlayer.objects.filter(
        parent=e.parent, team_id=e.team_id, player_id=e.player_id, revoked_at__isnull=True
    ).first()
    if g and "profile" in effective_scope(g):
        p = Player.objects.get(pk=e.player_id)
        return f"{p.first_name} {p.last_name}".strip()
    return "Карточка без разрешения на просмотр личных данных"


class PrivacySubjectOutput(serializers.Serializer):
    id = serializers.UUIDField()
    player_id = serializers.UUIDField()
    team_id = serializers.UUIDField()
    label = serializers.CharField()
    evidence_expires_at = serializers.DateTimeField()


class PrivacySubjects(GenericAPIView):
    serializer_class = PrivacySubjectOutput

    @transaction.atomic
    def get(self, request):
        account(request.user, "parent")
        rows = []
        seen = set()
        for original in AccessEvidence.objects.filter(parent=request.user).order_by("-created_at", "pk"):
            try:
                e = own_evidence(request.user, original.pk)
            except PermissionDenied:
                continue
            pair = (e.team_id, e.player_id)
            if pair not in seen:
                seen.add(pair)
                rows.append(
                    {
                        "id": e.pk,
                        "player_id": e.player_id,
                        "team_id": e.team_id,
                        "label": label(e),
                        "evidence_expires_at": e.expires_at,
                    }
                )
        page = self.paginate_queryset(rows)
        return self.get_paginated_response(self.get_serializer(page, many=True).data)


class DocumentOutput(serializers.ModelSerializer):
    class Meta:
        model = InformationDocument
        fields = ("id", "purpose", "version", "title", "body", "approved_at", "review_at", "acceptance_enabled")
        read_only_fields = fields


class ConsentReceipt(ConsentSerializer):
    source = serializers.SerializerMethodField()
    can_revoke = serializers.SerializerMethodField()
    review_at = serializers.DateTimeField(allow_null=True, read_only=True)
    expires_at = serializers.DateTimeField(allow_null=True, read_only=True, default=None)

    def get_source(self, row) -> str:
        return "privacy"

    def get_can_revoke(self, row) -> bool:
        return row.status != "revoked"

    representative_name = serializers.SerializerMethodField()
    effective_status = serializers.SerializerMethodField()
    document_id = serializers.SerializerMethodField()

    def get_representative_name(self, row) -> str:
        return f"{row.representative.first_name} {row.representative.last_name}".strip()

    def get_effective_status(self, row) -> str:
        if row.status == "revoked":
            return "revoked"
        if row.status != "active":
            return "not_effective"
        if row.review_at <= timezone.now():
            return "review_due"
        return "active" if domain().authority_current(row) else "authority_expired"

    def get_document_id(self, row) -> str | None:
        doc = InformationDocument.objects.filter(purpose=row.purpose, version=row.document_version).first()
        return str(doc.pk) if doc else None

    class Meta(ConsentSerializer.Meta):
        fields = (
            "id",
            "purpose",
            "document_version",
            "review_at",
            "status",
            "revoked_at",
            "created_at",
            "representative_name",
            "effective_status",
            "document_id",
            "source",
            "can_revoke",
            "expires_at",
        )
        read_only_fields = fields


class PrivacyContextOutput(serializers.Serializer):
    subject = PrivacySubjectOutput()
    policy_ready = serializers.BooleanField()
    can_accept = serializers.BooleanField()
    documents = DocumentOutput(many=True)
    consents = ConsentReceipt(many=True)
    processing = serializers.DictField(child=serializers.BooleanField())


class PrivacyContext(GenericAPIView):
    serializer_class = PrivacyContextOutput

    @transaction.atomic
    def get(self, request, evidence_id):
        e = own_evidence(request.user, evidence_id)
        config = configured_policy()
        docs = [
            d
            for d in InformationDocument.objects.select_related("approved_by").order_by("purpose", "version")
            if active_context(e) and current_document(d, config)
        ]
        consents = (
            Consent.objects.filter(representative=request.user, subject_id=e.player_id, scope_id=e.team_id)
            .select_related("representative")
            .order_by("-created_at", "pk")
        )
        return Response(
            {
                "subject": PrivacySubjectOutput(
                    {
                        "id": e.pk,
                        "player_id": e.player_id,
                        "team_id": e.team_id,
                        "label": label(e),
                        "evidence_expires_at": e.expires_at,
                    }
                ).data,
                "policy_ready": bool(config),
                "can_accept": active_context(e),
                "documents": DocumentOutput(docs, many=True).data,
                "consents": context_receipts(consents, e),
                "processing": {
                    p: processing_current(e.team_id, e.player_id, p) for p in ("profile", "photo", "assessment")
                },
            }
        )


class DocumentRead(GenericAPIView):
    serializer_class = DocumentOutput

    @transaction.atomic
    def get(self, request, document_id):
        doc = get_object_or_404(InformationDocument, pk=document_id)
        own_receipt = Consent.objects.filter(
            representative=request.user, purpose=doc.purpose, document_version=doc.version
        ).exists()
        own_receipt = (
            own_receipt
            or PlayerConsent.objects.filter(
                granted_by=request.user,
                verification__representative=request.user,
                purpose=doc.purpose,
                document_version=doc.version,
            ).exists()
        )
        if not own_receipt:
            evidence_id = serializers.UUIDField().run_validation(request.query_params.get("evidence_id"))
            own_evidence(request.user, evidence_id, active=True)
            if not current_document(doc, configured_policy()):
                raise PermissionDenied()
        return Response(self.get_serializer(doc).data)


class AcceptanceInput(StrictSerializer):
    evidence_id = serializers.UUIDField()
    document_id = serializers.UUIDField()
    acknowledged = serializers.BooleanField()

    def validate_acknowledged(self, value):
        if not value:
            raise serializers.ValidationError("Ознакомьтесь с информационным документом")
        return value


class RepresentativeConsent(GenericAPIView):
    serializer_class = ConsentReceipt

    @transaction.atomic
    def post(self, request):
        data = AcceptanceInput(data=request.data)
        data.is_valid(raise_exception=True)
        values = data.validated_data
        actor = lock_parent(request.user)
        e = own_evidence(actor, values["evidence_id"], active=True)
        doc = get_object_or_404(
            InformationDocument.objects.select_for_update(of=("self",)).select_related("approved_by"),
            pk=values["document_id"],
        )
        config = services.policy()
        if not current_document(doc, config) or len(e.verification) > 80:
            raise ValidationError("Документ или проверка полномочий недоступны для предоставления согласия")
        review = min(e.expires_at, doc.review_at)
        consent = Consent.objects.filter(
            representative=actor,
            subject_id=e.player_id,
            scope_id=e.team_id,
            purpose=doc.purpose,
            document_version=doc.version,
            authority_reference=e.verification,
            status="active",
            review_at__gt=timezone.now(),
        ).first()
        created = consent is None
        if created:
            consent = Consent.objects.create(
                representative=actor,
                subject_id=e.player_id,
                scope_id=e.team_id,
                purpose=doc.purpose,
                document_version=doc.version,
                authority_reference=e.verification,
                review_at=review,
            )
            services.audit(actor, "consent.granted", consent)
        # Recording consent is not an operator decision to begin processing.
        return Response(ConsentReceipt(consent).data, status=201 if created else 200)


class OwnSubjectRequests(SubjectRequests):
    def get_queryset(self):
        return super().get_queryset().filter(requester=self.request.user)


class LegacyReceiptOutput(serializers.Serializer):
    status = serializers.CharField()
    id = serializers.UUIDField()
    purpose = serializers.CharField()
    document_version = serializers.CharField()
    representative_name = serializers.CharField()
    created_at = serializers.DateTimeField()
    review_at = serializers.DateTimeField(allow_null=True)
    expires_at = serializers.DateTimeField(allow_null=True)
    revoked_at = serializers.DateTimeField(allow_null=True)
    effective_status = serializers.CharField()
    document_id = serializers.UUIDField(allow_null=True)
    source = serializers.CharField()
    can_revoke = serializers.BooleanField()


def legacy_binding(row, e):
    return (
        row.granted_by_id == e.parent_id
        and row.verification.representative_id == e.parent_id
        and PlayerBasis.objects.filter(
            consent=row,
            team_id=e.team_id,
            player_id=e.player_id,
            purpose=row.purpose,
            document_version=row.document_version,
        ).exists()
    )


def legacy_receipt(row, e):
    now = timezone.now()
    v = row.verification
    if row.revoked_at or row.status == "revoked":
        state = "revoked"
    elif row.status != "granted" or row.granted_at > now:
        state = "not_effective"
    elif row.expires_at and row.expires_at <= now:
        state = "expired"
    elif (
        v.status != "verified"
        or not v.verified_at
        or v.verified_at > now
        or (v.expires_at and v.expires_at <= now)
        or not v.evidence_reference.strip()
        or not row.evidence_reference.strip()
    ):
        state = "authority_expired"
    else:
        state = "active"
    contexts = set(PlayerBasis.objects.filter(consent=row).values_list("team_id", "player_id"))
    doc = InformationDocument.objects.filter(purpose=row.purpose, version=row.document_version).first()
    return LegacyReceiptOutput(
        {
            "id": row.pk,
            "purpose": row.purpose,
            "document_version": row.document_version,
            "representative_name": f"{row.granted_by.first_name} {row.granted_by.last_name}".strip(),
            "created_at": row.granted_at,
            "review_at": v.expires_at,
            "expires_at": row.expires_at,
            "revoked_at": row.revoked_at,
            "effective_status": state,
            "document_id": doc.pk if doc else None,
            "status": "revoked" if row.status == "revoked" or row.revoked_at else "active",
            "source": "players",
            "can_revoke": state != "revoked" and contexts == {(e.team_id, e.player_id)},
        }
    ).data


def context_receipts(consents, e):
    entries = [(r.created_at, ConsentReceipt(r).data) for r in consents]
    ids = PlayerBasis.objects.filter(
        team_id=e.team_id,
        player_id=e.player_id,
        consent__granted_by=e.parent,
        consent__verification__representative=e.parent,
    ).values_list("consent_id", flat=True)
    for row in PlayerConsent.objects.filter(pk__in=ids).select_related("verification", "granted_by"):
        if legacy_binding(row, e):
            entries.append((row.granted_at, legacy_receipt(row, e)))
    return [r for _, r in sorted(entries, key=lambda pair: pair[0], reverse=True)]


class LegacyConsentRevoke(GenericAPIView):
    serializer_class = LegacyReceiptOutput

    @transaction.atomic
    def post(self, request, consent_id):
        data = EvidenceInput(data=request.data)
        data.is_valid(raise_exception=True)
        actor = lock_parent(request.user)
        e = own_evidence(actor, data.validated_data["evidence_id"])
        row = get_object_or_404(
            PlayerConsent.objects.select_for_update(of=("self",)),
            pk=consent_id,
            granted_by=actor,
            verification__representative=actor,
        )
        if not legacy_binding(row, e):
            raise PermissionDenied()
        contexts = set(PlayerBasis.objects.filter(consent=row).values_list("team_id", "player_id"))
        if contexts != {(e.team_id, e.player_id)}:
            raise ValidationError("Согласие связано с несколькими контекстами. Требуется отдельное обращение оператору")
        if row.status != "revoked" or not row.revoked_at:
            row.status, row.revoked_at = "revoked", timezone.now()
            row.save(update_fields=["status", "revoked_at"])
            PlayerBasis.objects.filter(consent=row, revoked_at__isnull=True).update(
                status="revoked", revoked_at=row.revoked_at
            )
            services.audit(actor, "consent.legacy_revoked", row)
        # Do not create privacy-purpose history or change canonical cutover rules.
        return Response(legacy_receipt(row, e))
