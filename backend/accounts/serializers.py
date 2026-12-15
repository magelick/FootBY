from django.contrib.auth.password_validation import validate_password
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from core.serializers import StrictInputMixin

from .models import CustomUser, UserRole


class RegisterSerializer(StrictInputMixin, serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True, trim_whitespace=False)
    first_name = serializers.CharField(max_length=150)
    last_name = serializers.CharField(max_length=150)

    def validate_password(self, value):
        validate_password(value)
        return value


class LoginSerializer(StrictInputMixin, serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True)


class EmailSerializer(StrictInputMixin, serializers.Serializer):
    email = serializers.EmailField()


class TokenSerializer(StrictInputMixin, serializers.Serializer):
    token = serializers.CharField()


class ResetConfirmSerializer(TokenSerializer):
    password = serializers.CharField(write_only=True)

    def validate_password(self, value):
        validate_password(value)
        return value


class UserSerializer(serializers.ModelSerializer):
    roles = serializers.SerializerMethodField()

    class Meta:
        model = CustomUser
        fields = (
            "id",
            "email",
            "first_name",
            "last_name",
            "status",
            "email_verified_at",
            "roles",
            "created_at",
            "updated_at",
        )
        read_only_fields = fields

    @extend_schema_field(serializers.ListField(child=serializers.CharField()))
    def get_roles(self, obj):
        return list(obj.roles.order_by("role").values_list("role", flat=True))


class ErrorSerializer(serializers.Serializer):
    code = serializers.CharField()
    message = serializers.CharField()
    field_errors = serializers.DictField(child=serializers.ListField(child=serializers.CharField()))


class MessageSerializer(serializers.Serializer):
    message = serializers.CharField()


class RoleSerializer(StrictInputMixin, serializers.Serializer):
    role = serializers.ChoiceField(choices=UserRole.Role.choices)
