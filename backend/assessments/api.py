from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.generics import GenericAPIView
from rest_framework.response import Response

from . import services
from .access import context
from .models import Assessment, AssessmentMetric, MethodologyVersion, TestProtocol


class StrictSerializer(serializers.Serializer):
    def to_internal_value(self, data):
        if not isinstance(data, dict) or set(data) - set(self.fields):
            raise ValidationError({"non_field_errors": ["Неизвестные поля"]})
        return super().to_internal_value(data)


class MetricInput(StrictSerializer):
    protocol = serializers.IntegerField(min_value=1)
    status = serializers.ChoiceField(choices=AssessmentMetric.Status.choices)
    raw_values = serializers.JSONField(required=False, default=dict)
    conditions = serializers.CharField(required=False, max_length=4000)


class CreateInput(StrictSerializer):
    team_id = serializers.UUIDField()
    version = serializers.UUIDField()
    tested_on = serializers.DateField()
    metrics = MetricInput(many=True, max_length=100)
    comment = serializers.CharField(required=False, allow_blank=True, max_length=2000)


class CorrectionInput(CreateInput):
    correction_reason = serializers.CharField(max_length=1000)


class EditInput(StrictSerializer):
    metrics = MetricInput(many=True, required=False, max_length=100)
    comment = serializers.CharField(required=False, allow_blank=True, max_length=2000)


class MetricOutput(serializers.ModelSerializer):
    class Meta:
        model = AssessmentMetric
        fields = (
            "protocol",
            "status",
            "raw_values",
            "result",
            "unit",
            "conditions",
        )


class AssessmentOutput(serializers.ModelSerializer):
    author_name = serializers.SerializerMethodField()
    version_label = serializers.CharField(source="version.label", read_only=True)
    methodology_name = serializers.CharField(source="version.methodology.name", read_only=True)

    @staticmethod
    def get_author_name(obj) -> str:
        return f"{obj.author.first_name} {obj.author.last_name}".strip() or "Тренер"

    age_on_test = serializers.IntegerField(min_value=0, max_value=32767, read_only=True)

    metrics = MetricOutput(many=True)

    class Meta:
        model = Assessment
        fields = (
            "id",
            "player_id",
            "team_id",
            "author",
            "author_name",
            "version",
            "version_label",
            "methodology_name",
            "age_category",
            "tested_on",
            "age_on_test",
            "status",
            "comment",
            "supersedes",
            "correction_reason",
            "chain_id",
            "is_current",
            "created_at",
            "published_at",
            "metrics",
        )


class ProtocolOutput(serializers.ModelSerializer):
    frequency_days = serializers.IntegerField(min_value=0, max_value=32767, read_only=True)

    criterion_code = serializers.CharField(source="criterion.code")
    criterion_name = serializers.CharField(source="criterion.name")
    category = serializers.CharField(source="criterion.category")
    min_age = serializers.IntegerField(source="age_category.min_age")
    max_age = serializers.IntegerField(source="age_category.max_age")

    class Meta:
        model = TestProtocol
        fields = (
            "id",
            "criterion_code",
            "criterion_name",
            "category",
            "age_category",
            "min_age",
            "max_age",
            "formula",
            "unit",
            "conditions",
            "frequency_days",
            "minimum",
            "maximum",
            "required",
            "anchors",
        )


class VersionOutput(serializers.ModelSerializer):
    methodology_name = serializers.CharField(source="methodology.name", read_only=True)
    protocols = ProtocolOutput(source="testprotocol_set", many=True)

    class Meta:
        model = MethodologyVersion
        fields = (
            "id",
            "methodology",
            "methodology_name",
            "label",
            "status",
            "approved_at",
            "protocols",
        )


class Methodologies(GenericAPIView):
    serializer_class = VersionOutput

    def get(self, request):
        query = MethodologyVersion.objects.filter(status="approved").order_by("methodology_id", "label")
        page = self.paginate_queryset(query)
        return self.get_paginated_response(self.get_serializer(page, many=True).data)


class AssessmentList(GenericAPIView):
    serializer_class = AssessmentOutput

    def query(self, request, player_id):
        team = serializers.UUIDField().run_validation(request.query_params.get("team_id"))
        scope = context(request.user, team, player_id)
        query = (
            Assessment.objects.filter(team_id=team, player_id=player_id)
            .select_related("author", "version__methodology")
            .prefetch_related("metrics")
            .order_by("-tested_on", "-created_at", "-pk")
        )
        if not scope.get("can_write", False):
            query = query.filter(status="published")
        for param, lookup in (("from", "tested_on__gte"), ("to", "tested_on__lte")):
            if param in request.query_params:
                query = query.filter(**{lookup: serializers.DateField().run_validation(request.query_params[param])})
        if "version" in request.query_params:
            query = query.filter(version_id=serializers.UUIDField().run_validation(request.query_params["version"]))
        return query

    def get(self, request, player_id):
        page = self.paginate_queryset(self.query(request, player_id))
        return self.get_paginated_response(self.get_serializer(page, many=True).data)

    @extend_schema(request=CreateInput, responses={201: AssessmentOutput})
    def post(self, request, player_id):
        data = CreateInput(data=request.data)
        data.is_valid(raise_exception=True)
        result = services.create(request.user, player_id, data.validated_data)
        return Response(AssessmentOutput(result).data, status=201)


class AssessmentDetail(GenericAPIView):
    serializer_class = AssessmentOutput

    def accessible(self, request, pk, *, write=False):
        result = get_object_or_404(Assessment, pk=pk)
        scope = context(request.user, result.team_id, result.player_id, write=write)
        if result.status == "draft" and not scope.get("can_write", False):
            raise NotFound()
        return result

    def get(self, request, pk):
        return Response(self.get_serializer(self.accessible(request, pk)).data)

    @extend_schema(request=EditInput, responses=AssessmentOutput)
    def patch(self, request, pk):
        self.accessible(request, pk, write=True)
        data = EditInput(data=request.data)
        data.is_valid(raise_exception=True)
        return Response(AssessmentOutput(services.edit(pk, request.user, data.validated_data)).data)


class Publish(AssessmentDetail):
    http_method_names = (
        "post",
        "options",
    )

    @extend_schema(request=None, responses={200: AssessmentOutput, 409: None})
    def post(self, request, pk):
        self.accessible(request, pk, write=True)
        if request.data:
            raise ValidationError("Публикация не принимает поля")
        return Response(AssessmentOutput(services.publish(pk, request.user)).data)


class Correct(AssessmentDetail):
    http_method_names = (
        "post",
        "options",
    )

    @extend_schema(request=CorrectionInput, responses={201: AssessmentOutput, 409: None})
    def post(self, request, pk):
        self.accessible(request, pk, write=True)
        data = CorrectionInput(data=request.data)
        data.is_valid(raise_exception=True)
        return Response(AssessmentOutput(services.correct(pk, request.user, data.validated_data)).data, status=201)


class Progress(AssessmentList):
    http_method_names = (
        "get",
        "options",
    )

    @extend_schema(responses=AssessmentOutput(many=True))
    def get(self, request, player_id):
        # Return current observations explicitly separated by version, criterion and unit.
        # There is deliberately no unapproved aggregate or cross-version conversion.
        page = self.paginate_queryset(self.query(request, player_id).filter(status="published", is_current=True))
        return self.get_paginated_response(self.get_serializer(page, many=True).data)


class ParentAssessmentList(AssessmentList):
    http_method_names = ("get", "options")

    def query(self, request, player_id):
        from parent_access.services import require_access

        team_id = serializers.UUIDField().run_validation(request.query_params.get("team_id"))
        # A combined coach/parent account must possess an actual parent grant here.
        require_access(request.user, team_id, player_id, "assessments")
        return super().query(request, player_id).filter(status="published")


class ParentProgress(ParentAssessmentList):
    def get(self, request, player_id):
        page = self.paginate_queryset(self.query(request, player_id).filter(is_current=True))
        return self.get_paginated_response(self.get_serializer(page, many=True).data)


class ParentAssessmentDetail(AssessmentDetail):
    http_method_names = ("get", "options")

    def accessible(self, request, pk, *, write=False):
        from parent_access.services import require_access

        result = get_object_or_404(Assessment, pk=pk, status="published")
        require_access(request.user, result.team_id, result.player_id, "assessments")
        return result
