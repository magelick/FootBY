from decimal import ROUND_HALF_UP, Decimal, InvalidOperation, localcontext

from django.core.exceptions import ValidationError as ModelValidationError
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import APIException, PermissionDenied, ValidationError

from privacy.events import assessment_recipients, emit

from .access import context
from .models import AgeCategory, Assessment, AssessmentMetric, MethodologyVersion, TestProtocol


class Conflict(APIException):
    status_code = 409
    default_detail = "Оценка уже опубликована или исправлена"


@transaction.atomic
def approve(version_id, actor):
    if not actor.is_active or not actor.is_staff or not actor.has_perm("assessments.approve_methodology"):
        raise PermissionDenied()
    version = MethodologyVersion.objects.select_for_update().get(pk=version_id)
    if version.status != MethodologyVersion.Status.DRAFT:
        raise ValidationError("Версия уже утверждена")
    protocols = list(TestProtocol.objects.filter(version=version))
    if not protocols:
        raise ValidationError("Пустая методика")
    try:
        for age in AgeCategory.objects.filter(version=version):
            age.full_clean()
            if not any(p.age_category_id == age.pk for p in protocols):
                raise ModelValidationError("Возрастная группа без протоколов")
        for protocol in protocols:
            protocol.full_clean()
    except ModelValidationError as exc:
        raise ValidationError(exc.messages) from exc
    version.status = MethodologyVersion.Status.APPROVED
    version.approved_by = actor
    version.approved_at = timezone.now()
    version.save()
    return version


def number(value):
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        raise ValidationError("Ожидается конечное число")
    try:
        result = Decimal(str(value))
    except InvalidOperation as exc:
        raise ValidationError("Неверное число") from exc
    if not result.is_finite() or abs(result) > Decimal(1000000000):
        raise ValidationError("Число вне допустимых границ")
    return result


def calculate(protocol, raw):
    if not isinstance(raw, dict):
        raise ValidationError("Неверные исходные значения")
    with localcontext() as ctx:
        ctx.prec = 40
        if protocol.formula == TestProtocol.Formula.PERCENT:
            if set(raw) != {"successful", "attempts"}:
                raise ValidationError("Нужны successful и attempts")
            successful, attempts = number(raw["successful"]), number(raw["attempts"])
            if attempts <= 0 or successful < 0 or successful > attempts:
                raise ValidationError("Неверное число попыток")
            if successful != successful.to_integral_value() or attempts != attempts.to_integral_value():
                raise ValidationError("Количество попыток должно быть целым")
            result = successful / attempts * 100
        elif protocol.formula in (TestProtocol.Formula.IDENTITY, TestProtocol.Formula.OBSERVATION):
            if set(raw) != {"value"}:
                raise ValidationError("Нужно value")
            result = number(raw["value"])
            if protocol.formula == TestProtocol.Formula.OBSERVATION and result != result.to_integral_value():
                raise ValidationError("Оценка наблюдения должна быть целой")
        else:
            raise ValidationError("Неизвестный протокол")
        if result < protocol.minimum or result > protocol.maximum:
            raise ValidationError("Результат вне диапазона")
        return result.quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)


def metrics_for(version, age_category, items):
    protocols = {str(p.pk): p for p in TestProtocol.objects.filter(version=version, age_category=age_category)}
    seen, metrics = set(), []
    for item in items:
        key = str(item["protocol"])
        if key not in protocols or key in seen:
            raise ValidationError("Неверный или повторный критерий")
        seen.add(key)
        protocol = protocols[key]
        status = item["status"]
        raw = item.get("raw_values", {})
        if not isinstance(raw, dict):
            raise ValidationError("Исходные значения должны быть объектом")
        if status == AssessmentMetric.Status.NOT_MEASURED:
            if raw:
                raise ValidationError("Неизмеренный показатель не содержит значений")
            result = None
        else:
            result = calculate(protocol, raw)
        conditions = item.get("conditions", protocol.conditions)
        if not isinstance(conditions, str) or not conditions.strip() or len(conditions) > 4000:
            raise ValidationError("Нужны условия теста")
        metrics.append(
            AssessmentMetric(
                protocol=protocol,
                status=status,
                raw_values=raw,
                result=result,
                unit=protocol.unit,
                conditions=conditions,
            )
        )
    if any(p.required and key not in seen for key, p in protocols.items()):
        raise ValidationError("Отсутствуют обязательные показатели; укажите not_measured при отсутствии данных")
    return metrics


@transaction.atomic
def create(actor, player_id, data, *, supersedes=None):
    scope = context(actor, data["team_id"], player_id, write=True)
    version = MethodologyVersion.objects.select_for_update().filter(pk=data["version"], status="approved").first()
    if not version:
        raise ValidationError("Нужна утверждённая методика")
    tested_on = data["tested_on"]
    birth = scope["birth_date"]
    if birth is None:
        raise ValidationError("Для оценивания требуется проверенная дата рождения")
    if tested_on > timezone.localdate() or tested_on < birth:
        raise ValidationError("Неверная дата тестирования")
    age = tested_on.year - birth.year - ((tested_on.month, tested_on.day) < (birth.month, birth.day))
    category = AgeCategory.objects.filter(version=version, min_age__lte=age, max_age__gte=age).first()
    if not category:
        raise ValidationError("Нет методики для возраста на дату теста")
    metrics = metrics_for(version, category, data["metrics"])
    fields = {}
    if supersedes:
        if data["team_id"] != supersedes.team_id or player_id != supersedes.player_id:
            raise ValidationError("Нельзя изменить контекст цепочки")
        fields = {
            "supersedes": supersedes,
            "chain_id": supersedes.chain_id,
            "correction_reason": data["correction_reason"],
        }
    assessment = Assessment.objects.create(
        player_id=player_id,
        team_id=data["team_id"],
        author=actor,
        version=version,
        age_category=category,
        tested_on=tested_on,
        age_on_test=age,
        comment=data.get("comment", ""),
        **fields,
    )
    for metric in metrics:
        metric.assessment = assessment
    AssessmentMetric.objects.bulk_create(metrics)
    return assessment


@transaction.atomic
def edit(assessment_id, actor, data):
    assessment = Assessment.objects.select_for_update().get(pk=assessment_id)
    context(actor, assessment.team_id, assessment.player_id, write=True)
    if assessment.status != Assessment.Status.DRAFT:
        raise Conflict()
    if "metrics" in data:
        metrics = metrics_for(assessment.version, assessment.age_category, data["metrics"])
        assessment.metrics.all().delete()
        for metric in metrics:
            metric.assessment = assessment
        AssessmentMetric.objects.bulk_create(metrics)
    if "comment" in data:
        assessment.comment = data["comment"]
    assessment.save()
    return assessment


@transaction.atomic
def publish(assessment_id, actor):
    assessment = Assessment.objects.select_for_update().get(pk=assessment_id)
    context(actor, assessment.team_id, assessment.player_id, write=True)
    if assessment.status != Assessment.Status.DRAFT:
        raise Conflict()
    if assessment.supersedes_id:
        previous = Assessment.objects.select_for_update().get(pk=assessment.supersedes_id)
        if not previous.is_current:
            raise Conflict()
        previous.is_current = False
        previous.save(update_fields=["is_current"])
    assessment.status = Assessment.Status.PUBLISHED
    assessment.is_current = True
    assessment.published_at = timezone.now()
    assessment.save()
    emit("assessment_published", actor, assessment, assessment_recipients(assessment, actor))
    return assessment


@transaction.atomic
def correct(assessment_id, actor, data):
    previous = Assessment.objects.select_for_update().get(pk=assessment_id)
    context(actor, previous.team_id, previous.player_id, write=True)
    if not previous.is_current or previous.status != Assessment.Status.PUBLISHED:
        raise Conflict()
    if not data.get("correction_reason", "").strip():
        raise ValidationError("Нужна причина исправления")
    return create(actor, previous.player_id, data, supersedes=previous)
