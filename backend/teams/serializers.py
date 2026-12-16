from datetime import date

from rest_framework import serializers

from core.serializers import StrictInputMixin

from .models import Team, TeamCoach


class TeamSerializer(StrictInputMixin, serializers.ModelSerializer):
    birth_year = serializers.IntegerField(min_value=0, max_value=32767, required=False, allow_null=True)
    role = serializers.SerializerMethodField()
    player_count = serializers.SerializerMethodField()

    @staticmethod
    def get_player_count(obj) -> int:
        from .frontend import lawful_members

        return len(lawful_members(obj))

    def get_role(self, obj) -> str | None:
        request = self.context.get("request")
        if not request:
            return None
        return (
            TeamCoach.objects.filter(team=obj, coach=request.user, status="active", left_at__isnull=True)
            .values_list("role", flat=True)
            .first()
        )

    class Meta:
        model = Team
        fields = (
            "id",
            "name",
            "role",
            "player_count",
            "birth_year",
            "age_category",
            "logo",
            "city",
            "description",
            "status",
            "retention_review_required_at",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "status", "retention_review_required_at", "created_at", "updated_at")

    def validate_logo(self, value):
        from urllib.parse import urlsplit

        if value:
            try:
                url = urlsplit(value)
                port = url.port
                valid = url.scheme == "https" and bool(url.hostname) and url.username is None and url.password is None
                valid = valid and (port is None or 1 <= port <= 65535)
            except ValueError:
                valid = False
            if not valid:
                raise serializers.ValidationError("Use a public HTTPS logo link")
        return value

    def validate_birth_year(self, value):
        if value is not None and (value < 1900 or value > date.today().year):
            raise serializers.ValidationError("Неверный год рождения")
        return value


class InvitationSerializer(StrictInputMixin, serializers.Serializer):
    email = serializers.EmailField()


class TransferSerializer(StrictInputMixin, serializers.Serializer):
    recipient_id = serializers.UUIDField()
    reason = serializers.CharField(allow_blank=False, max_length=1000)


class ReasonSerializer(StrictInputMixin, serializers.Serializer):
    reason = serializers.CharField(allow_blank=False, max_length=1000)


class CoachMembershipSerializer(serializers.Serializer):
    first_name = serializers.CharField()
    last_name = serializers.CharField()
    id = serializers.UUIDField()
    coach_id = serializers.UUIDField()
    role = serializers.ChoiceField(choices=["primary", "assistant"])
    joined_at = serializers.DateTimeField()


class PlayerMembershipSerializer(serializers.Serializer):
    first_name = serializers.CharField()
    last_name = serializers.CharField()
    birth_date = serializers.DateField(allow_null=True)
    id = serializers.UUIDField()
    player_id = serializers.UUIDField()
    shirt_number = serializers.IntegerField(allow_null=True)


class TeamEventSerializer(serializers.Serializer):
    participant = serializers.CharField()
    id = serializers.UUIDField()
    actor_id = serializers.UUIDField(allow_null=True)
    coach_id = serializers.UUIDField(allow_null=True)
    player_id = serializers.UUIDField(allow_null=True)
    action = serializers.CharField()
    reason = serializers.CharField()
    created_at = serializers.DateTimeField()


class InvitationResultSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    email = serializers.EmailField(required=False)
    role = serializers.CharField(required=False)
    status = serializers.CharField()
    expires_at = serializers.DateTimeField(required=False)


class TransferResultSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    recipient_id = serializers.UUIDField(required=False)
    status = serializers.CharField()
    expires_at = serializers.DateTimeField(required=False)
