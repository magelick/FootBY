from django import forms
from django.contrib import admin
from django.utils import timezone

from .models import AccessAudit, AccessEvidence, CoachDirectory


class EvidenceForm(forms.ModelForm):
    class Meta:
        model = AccessEvidence
        exclude = ("verified_by",)

    def clean(self):
        data = super().clean()
        scope = data.get("scope", self.instance.scope)
        if not isinstance(scope, list) or not scope or any(x not in {"profile", "media", "assessments"} for x in scope):
            raise forms.ValidationError("Scope должен содержать разрешённые цели")
        if data.get("expires_at") and data["expires_at"] <= timezone.now():
            raise forms.ValidationError("Нужен действующий срок")
        return data


@admin.register(AccessEvidence)
class EvidenceAdmin(admin.ModelAdmin):
    form = EvidenceForm
    readonly_fields = (
        "verified_by",
        "created_at",
    )

    def get_readonly_fields(self, request, obj=None):
        if obj:
            return self.readonly_fields + (
                "parent",
                "team_id",
                "player_id",
                "verification",
                "basis",
                "scope",
                "expires_at",
            )
        return self.readonly_fields

    def save_model(self, request, obj, form, change):
        if not change:
            obj.verified_by = request.user
        super().save_model(request, obj, form, change)


@admin.register(CoachDirectory)
class DirectoryAdmin(admin.ModelAdmin):
    readonly_fields = ("approved_by",)

    def save_model(self, request, obj, form, change):
        obj.approved_by = request.user
        super().save_model(request, obj, form, change)


@admin.register(AccessAudit)
class AuditAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
