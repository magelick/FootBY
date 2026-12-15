from django.contrib import admin, messages
from django.core.exceptions import ValidationError
from rest_framework.exceptions import APIException

from .models import AgeCategory, AssessmentMethodology, Criterion, MethodologyVersion, TestProtocol
from .services import approve


class ProtectedAdmin(admin.ModelAdmin):
    def has_delete_permission(self, request, obj=None):
        # Bulk deletion bypasses model.delete; disallow deletion for the entire catalogue.
        return False

    def get_readonly_fields(self, request, obj=None):
        if obj:
            version = (
                MethodologyVersion.objects.get(pk=obj.pk)
                if isinstance(obj, MethodologyVersion)
                else MethodologyVersion.objects.get(pk=obj.version_id)
            )
            if version.status == "approved":
                return [field.name for field in obj._meta.fields]
        return super().get_readonly_fields(request, obj)


@admin.register(MethodologyVersion)
class VersionAdmin(ProtectedAdmin):
    readonly_fields = (
        "status",
        "approved_by",
        "approved_at",
    )
    actions = ("approve_selected",)

    @admin.action(description="Утвердить версию методики", permissions=["approve"])
    def approve_selected(self, request, queryset):
        for version in queryset:
            try:
                approve(version.pk, request.user)
            except (APIException, ValidationError) as exc:
                self.message_user(request, str(exc), messages.ERROR)

    def has_approve_permission(self, request):
        return request.user.has_perm("assessments.approve_methodology")


for model in (AgeCategory, Criterion, TestProtocol):
    admin.site.register(model, ProtectedAdmin)


@admin.register(AssessmentMethodology)
class MethodologyAdmin(admin.ModelAdmin):
    def has_delete_permission(self, request, obj=None):
        return False

    def get_readonly_fields(self, request, obj=None):
        if obj and obj.methodologyversion_set.filter(status="approved").exists():
            return ["name"]
        return []
