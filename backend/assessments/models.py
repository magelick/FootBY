import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.db.models import Q


class AssessmentMethodology(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=150)


class MethodologyVersion(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        APPROVED = "approved", "Approved"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    methodology = models.ForeignKey(AssessmentMethodology, on_delete=models.PROTECT)
    label = models.CharField(max_length=40)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.DRAFT)
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, editable=False)
    approved_at = models.DateTimeField(null=True, editable=False)

    class Meta:
        constraints = (models.UniqueConstraint(fields=["methodology", "label"], name="unique_methodology_label"),)
        permissions = (("approve_methodology", "Can approve methodology versions"),)

    def save(self, *args, **kwargs):
        with transaction.atomic():
            previous = type(self).objects.select_for_update().filter(pk=self.pk).first()
            if previous and previous.status == self.Status.APPROVED:
                raise ValidationError("Утверждённая версия неизменяема; создайте новую")
            super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        if self.status == self.Status.APPROVED:
            raise ValidationError("Утверждённая версия неизменяема")
        return super().delete(*args, **kwargs)


class VersionDefinition(models.Model):
    version = models.ForeignKey(MethodologyVersion, on_delete=models.PROTECT)

    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        with transaction.atomic():
            version = MethodologyVersion.objects.select_for_update().get(pk=self.version_id)
            if version.status != MethodologyVersion.Status.DRAFT:
                raise ValidationError("Утверждённый справочник неизменяем")
            if self.pk:
                previous = type(self).objects.filter(pk=self.pk).first()
                if previous and previous.version_id != self.version_id:
                    raise ValidationError("Перенос между версиями запрещён")
            self.full_clean()
            super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        with transaction.atomic():
            version = MethodologyVersion.objects.select_for_update().get(pk=self.version_id)
            if version.status != MethodologyVersion.Status.DRAFT:
                raise ValidationError("Утверждённый справочник неизменяем")
            return super().delete(*args, **kwargs)


class AgeCategory(VersionDefinition):
    name = models.CharField(max_length=80)
    min_age = models.PositiveSmallIntegerField()
    max_age = models.PositiveSmallIntegerField()

    def clean(self):
        if self.min_age > self.max_age:
            raise ValidationError("Неверные границы возраста")
        if (
            type(self)
            .objects.filter(version_id=self.version_id, min_age__lte=self.max_age, max_age__gte=self.min_age)
            .exclude(pk=self.pk)
            .exists()
        ):
            raise ValidationError("Возрастные группы пересекаются")


class Criterion(VersionDefinition):
    code = models.SlugField()
    name = models.CharField(max_length=150)
    category = models.CharField(max_length=80)

    class Meta:
        constraints = (models.UniqueConstraint(fields=["version", "code"], name="unique_version_criterion"),)


class TestProtocol(VersionDefinition):
    class Formula(models.TextChoices):
        PERCENT = "percent", "Successful / attempts * 100"
        IDENTITY = "identity", "Raw measurement"
        OBSERVATION = "observation", "Anchored observation 1–5"

    criterion = models.ForeignKey(Criterion, on_delete=models.PROTECT)
    age_category = models.ForeignKey(AgeCategory, on_delete=models.PROTECT)
    formula = models.CharField(max_length=16, choices=Formula.choices)
    unit = models.CharField(max_length=40)
    conditions = models.TextField()
    frequency_days = models.PositiveSmallIntegerField()
    minimum = models.DecimalField(max_digits=16, decimal_places=6)
    maximum = models.DecimalField(max_digits=16, decimal_places=6)
    required = models.BooleanField(default=True)
    # Explicit anchors for all five observation values, never an AI-generated scale.
    anchors = models.JSONField(default=dict, blank=True)

    class Meta:
        constraints = (
            models.UniqueConstraint(fields=["version", "criterion", "age_category"], name="unique_age_protocol"),
        )

    def clean(self):
        if self.criterion.version_id != self.version_id or self.age_category.version_id != self.version_id:
            raise ValidationError("Критерий и возраст должны принадлежать версии")
        if self.minimum > self.maximum or not self.conditions.strip() or self.frequency_days < 1:
            raise ValidationError("Неверный протокол")
        if self.formula == self.Formula.PERCENT and (self.minimum != 0 or self.maximum != 100 or self.unit != "%"):
            raise ValidationError("Процентный протокол требует диапазон 0–100 и %")
        if self.formula == self.Formula.OBSERVATION:
            if not isinstance(self.anchors, dict):
                raise ValidationError("Описательная шкала должна быть объектом")
            if self.minimum != 1 or self.maximum != 5 or set(self.anchors) != {"1", "2", "3", "4", "5"}:
                raise ValidationError("Нужна описательная шкала 1–5")
            if any(not isinstance(v, str) or not v.strip() for v in self.anchors.values()):
                raise ValidationError("Пустые описания шкалы")


class Assessment(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        PUBLISHED = "published", "Published"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    # External BE-02/03 identities: resolved and authorized by the configured context adapter.
    player_id = models.UUIDField()
    team_id = models.UUIDField()
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    version = models.ForeignKey(MethodologyVersion, on_delete=models.PROTECT)
    age_category = models.ForeignKey(AgeCategory, on_delete=models.PROTECT)
    tested_on = models.DateField()
    age_on_test = models.PositiveSmallIntegerField()
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.DRAFT)
    comment = models.TextField(blank=True, max_length=2000)
    supersedes = models.ForeignKey("self", on_delete=models.PROTECT, null=True, related_name="corrections")
    correction_reason = models.CharField(max_length=1000, blank=True)
    chain_id = models.UUIDField(default=uuid.uuid4, editable=False)
    is_current = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    published_at = models.DateTimeField(null=True)

    class Meta:
        constraints = (
            models.UniqueConstraint(fields=["chain_id"], condition=Q(is_current=True), name="one_current_assessment"),
            models.CheckConstraint(condition=Q(is_current=False) | Q(status="published"), name="current_is_published"),
        )


class AssessmentMetric(models.Model):
    class Status(models.TextChoices):
        MEASURED = "measured", "Measured"
        NOT_MEASURED = "not_measured", "Not measured"

    assessment = models.ForeignKey(Assessment, on_delete=models.PROTECT, related_name="metrics")
    protocol = models.ForeignKey(TestProtocol, on_delete=models.PROTECT)
    status = models.CharField(max_length=16, choices=Status.choices)
    raw_values = models.JSONField(default=dict)
    result = models.DecimalField(max_digits=16, decimal_places=6, null=True)
    unit = models.CharField(max_length=40)
    conditions = models.TextField()

    class Meta:
        constraints = (models.UniqueConstraint(fields=["assessment", "protocol"], name="unique_assessment_protocol"),)
