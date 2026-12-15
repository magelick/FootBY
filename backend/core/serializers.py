from collections.abc import Mapping

from rest_framework import serializers


class StrictInputMixin:
    def to_internal_value(self, data):
        if not isinstance(data, Mapping):
            raise serializers.ValidationError({"non_field_errors": ["Ожидается объект"]})
        if any(key not in self.fields or self.fields[key].read_only for key in data):
            raise serializers.ValidationError({"non_field_errors": ["Недопустимые поля"]})
        return super().to_internal_value(data)
