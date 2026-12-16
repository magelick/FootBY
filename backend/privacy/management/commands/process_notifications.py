import json
from smtplib import SMTPException

from django.core.management.base import BaseCommand, CommandError

from privacy.events import expire_due
from privacy.models import Notification
from privacy.services import deliver


class Command(BaseCommand):
    help = "Expire due access lifecycles and retry pending generic service email."

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=100)

    def handle(self, *args, **options):
        limit = options["limit"]
        if not 1 <= limit <= 1000:
            raise CommandError("limit must be between1 and1000")
        expired = expire_due(limit)
        ids = list(
            Notification.objects.filter(email_requested=True, email_delivered_at__isnull=True)
            .order_by("created_at", "pk")
            .values_list("pk", flat=True)[:limit]
        )
        failed = 0
        for pk in ids:
            try:
                deliver(pk)
            except (OSError, SMTPException):
                failed += 1
        self.stdout.write(
            json.dumps(
                {
                    "expired": expired,
                    "attempted": len(ids),
                    "failed": failed,
                    "pending": Notification.objects.filter(
                        email_requested=True, email_delivered_at__isnull=True
                    ).count(),
                }
            )
        )
