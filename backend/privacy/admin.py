from django import forms
from django.contrib import admin
from django.utils import timezone

from .models import InformationDocument


class InformationDocumentForm(forms.ModelForm):
    class Meta:
        model = InformationDocument
        fields = "__all__"

    def clean_review_at(self):
        value = self.cleaned_data["review_at"]
        if self.instance._state.adding and value <= timezone.now():
            raise forms.ValidationError("Укажите будущую дату перепроверки новой версии документа")
        return value


@admin.register(InformationDocument)
class InformationDocumentAdmin(admin.ModelAdmin):
    form = InformationDocumentForm
    list_display = ("title", "purpose", "version", "acceptance_enabled", "review_at")
    readonly_fields = ("id", "created_at", "approved_by", "approved_at")

    def get_readonly_fields(self, request, obj=None):
        if obj:
            return self.readonly_fields + ("purpose", "version", "title", "body", "review_at")
        return self.readonly_fields

    def save_model(self, request, obj, form, change):
        if not change:
            obj.approved_by, obj.approved_at = request.user, timezone.now()
        super().save_model(request, obj, form, change)

    def has_delete_permission(self, request, obj=None):
        return False
