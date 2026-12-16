from django.db import transaction
from django.http import Http404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied
from rest_framework.generics import GenericAPIView
from rest_framework.response import Response

from parent_access.api import EmptyInput, validated
from parent_access.services import account

from . import services
from .integration import domain
from .models import Notification
from .notification_access import resolve


def role_for(request, *, legacy=False):
    role = request.query_params.get("role")
    if role is None and legacy:
        return None
    if role is None:
        roles = list(request.user.roles.values_list("role", flat=True))
        role = request.session.get("role_context") or (roles[0] if roles else None)
    if role not in {"coach", "parent"}:
        raise PermissionDenied()
    account(request.user, role)
    return role


def visible_ids(request, *, legacy=False):
    role = role_for(request, legacy=legacy)
    return [
        n.pk
        for n in Notification.objects.filter(recipient=request.user)
        if services.visible_notification(n, request.user, role)
    ]


@transaction.atomic
def mark_one(request, pk):
    validated(EmptyInput, request)
    role = role_for(request, legacy=True)
    item = Notification.objects.select_for_update().filter(pk=pk, recipient=request.user).first()
    if item is None or not services.visible_notification(item, request.user, role):
        raise Http404
    if not item.read_at:
        item.read_at = timezone.now()
        item.save(update_fields=["read_at"])
    return item


class CounterOutput(serializers.Serializer):
    unread_count = serializers.IntegerField(min_value=0)


class ReadAllOutput(CounterOutput):
    updated = serializers.IntegerField(min_value=0)


class TargetOutput(serializers.Serializer):
    target = serializers.CharField()


class Unread(GenericAPIView):
    serializer_class = CounterOutput

    def get(self, request):
        return Response(
            {"unread_count": Notification.objects.filter(pk__in=visible_ids(request), read_at__isnull=True).count()}
        )


class ReadAll(GenericAPIView):
    serializer_class = ReadAllOutput

    @transaction.atomic
    def post(self, request):
        validated(EmptyInput, request)
        ids = visible_ids(request)
        updated = Notification.objects.filter(pk__in=ids, read_at__isnull=True).update(read_at=timezone.now())
        remaining = Notification.objects.filter(pk__in=visible_ids(request), read_at__isnull=True).count()
        return Response({"updated": updated, "unread_count": remaining})


class OpenNotification(GenericAPIView):
    serializer_class = TargetOutput

    def get(self, request, pk):
        role = role_for(request)
        item = Notification.objects.filter(pk=pk, recipient=request.user).first()
        if not item or not services.visible_notification(item, request.user, role):
            raise Http404
        # Custom policy must explicitly support this resource in the active role.
        if not getattr(domain(), "can_view_in_role", None):
            raise Http404
        target = resolve(request.user, item.resource_type, item.resource_id, role)
        if target is None:
            raise Http404
        return Response({"target": target})
