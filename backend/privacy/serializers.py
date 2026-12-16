from collections.abc import Mapping

from rest_framework import serializers

from .models import AccountDeletionRequest, AuditLog, Consent, DataSubjectRequest, Notification, ProcessingBasis


class StrictSerializer(serializers.ModelSerializer):
    def to_internal_value(self, data):
        if not isinstance(data, Mapping):
            raise serializers.ValidationError({"non_field_errors": ["Ожидается объект"]})
        if set(data) - set(self.fields) or any(self.fields[k].read_only for k in data if k in self.fields):
            raise serializers.ValidationError({"non_field_errors": ["Недопустимые поля"]})
        return super().to_internal_value(data)


class ConsentSerializer(StrictSerializer):
    class Meta:
        model = Consent
        fields = (
            "id",
            "representative",
            "subject_id",
            "scope_id",
            "purpose",
            "document_version",
            "authority_reference",
            "review_at",
            "status",
            "revoked_at",
            "created_at",
        )
        read_only_fields = ("id", "status", "revoked_at", "created_at")


class BasisSerializer(StrictSerializer):
    class Meta:
        model = ProcessingBasis
        fields = (
            "id",
            "subject_id",
            "scope_id",
            "purpose",
            "kind",
            "document_version",
            "reference",
            "consent",
            "valid_until",
            "review_at",
            "revoked_at",
        )
        read_only_fields = ("id", "revoked_at")


class SubjectRequestSerializer(StrictSerializer):
    class Meta:
        model = DataSubjectRequest
        fields = ("id", "subject_id", "kind", "details", "status", "due_at", "policy_version", "resolved_at", "result")
        read_only_fields = ("id", "status", "due_at", "policy_version", "resolved_at", "result")


class DeletionSerializer(serializers.ModelSerializer):
    class Meta:
        model = AccountDeletionRequest
        fields = ("id", "status", "due_at", "domain_applied", "completed_at", "result")
        read_only_fields = fields


class AuditSerializer(serializers.ModelSerializer):
    class Meta:
        model = AuditLog
        fields = ("id", "actor", "action", "resource_type", "resource_id", "outcome", "created_at")


class NotificationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Notification
        fields = ("id", "type", "resource_type", "resource_id", "safe_payload", "created_at", "read_at")


class ResultSerializer(serializers.Serializer):
    result = serializers.CharField(max_length=500, allow_blank=False)


class DeleteConfirmationSerializer(serializers.Serializer):
    confirmed = serializers.BooleanField()

    def validate_confirmed(self, value):
        if not value:
            raise serializers.ValidationError("Требуется подтверждение последствий")
        return value
